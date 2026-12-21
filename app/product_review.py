"""Product-level checks against dated public filings, separate from the user's reports."""

import math
import re
from datetime import datetime

from app.market import CHINA, MarketUnavailable, payload, plain
from app.market_facts import END, KINDS, VERSION
from app.market_screen import index, period_key


BASE = 'https://emweb.securities.eastmoney.com/PC_HSF10/BusinessAnalysis'
OFFSET = re.compile('抵销|抵消|内部交易')
OTHER = re.compile('^(?:其他|其它|未分配|未分类|未列明|未披露)')


def number(value):
    return type(value) in (float, int) and abs(value) <= 1e18 and math.isfinite(value)


def product_rows(rows, symbol, financial):
    grouped = {}
    for item in rows:
        if not isinstance(item, dict) or item.get('SECURITY_CODE') != symbol[2:] or item.get('SECUCODE') != f'{symbol[2:]}.{symbol[:2]}':
            raise MarketUnavailable('产品来源的证券代码或交易所不一致，已停止比较。')
        if item.get('MAINOP_TYPE') != '2':
            continue
        date = item.get('REPORT_DATE')
        if not isinstance(date, str) or not re.fullmatch(r'20\d\d-\d\d-\d\d(?: 00:00:00)?', date):
            continue
        name = plain(item.get('ITEM_NAME')) if isinstance(item.get('ITEM_NAME'), str) else ''
        if re.match(r'^(?:其中|小计|合计|总计|营业收入合计|主营业务合计)', name):
            continue
        products = grouped.setdefault(date[:10], {})
        sales, cost = item.get('MAIN_BUSINESS_INCOME'), item.get('MAIN_BUSINESS_COST')
        share = item.get('MBI_RATIO')
        offset = bool(OFFSET.search(name))
        if (not name or len(name) > 120 or name in products or not number(sales) or (sales < 0 and not offset)
                or 0 < abs(sales) < .01
                or not number(share) or abs(share) > 2 or sales * share < 0):
            products[name] = None
            continue
        gross = margin = None
        if not financial and not offset and sales > 0 and number(cost) and cost >= 0:
            printed, rate = item.get('MAIN_BUSINESS_RPOFIT'), item.get('GROSS_RPOFIT_RATIO')
            if ((printed is None or number(printed) and abs(printed - (sales - cost)) <= 1)
                    and (rate is None or number(rate) and abs(rate - (sales - cost) / sales) <= .00001)):
                gross = round(sales - cost, 2)
                margin = gross / sales * 100
        products[name] = dict(name=name, sales=sales, share=share * 100, offset=offset, gross=gross, margin=margin)
    return grouped


def reconciled(products):
    if not products or not all(products.values()):
        return False
    total = sum(item['sales'] for item in products.values())
    if total < .01 or abs(sum(item['share'] for item in products.values()) - 100) > .01:
        return False
    return all(abs(item['sales'] / total * 100 - item['share']) <= .01 for item in products.values())


def breakdown(products, prior, revenue):
    complete = reconciled(products)
    rows = []
    for name, item in products.items():
        if not item:
            continue
        old = prior.get(name)
        change = effect = residual = delta = None
        if old and not item['offset'] and not OTHER.search(name):
            change = round(item['sales'] - old['sales'], 2)
            if old['margin'] is not None and item['margin'] is not None:
                delta = round(item['gross'] - old['gross'], 2)
                effect = round(change * old['margin'] / 100, 2)
                residual = round(delta - effect, 2)
        rows.append(dict(item, change=change, gross_change=delta, sales_effect=effect, margin_effect=residual,
                         previous_sales=old['sales'] if old else None, previous_margin=old['margin'] if old else None))
    rows.sort(key=lambda item: (item['offset'], -item['sales']))
    total = round(sum(item['sales'] for item in rows), 2) if complete else None
    gap = round(revenue - total, 2) if complete and number(revenue) else None
    comparable = [item for item in rows if item['gross_change'] is not None]
    driver = max(comparable, key=lambda item: abs(item['gross_change']), default=None)
    return dict(rows=rows, complete=complete, total=total, gap=gap, revenue=revenue,
                skipped=len(products) - len(rows),
                comparable=len(comparable), driver=driver['name'] if driver and driver['gross_change'] else None)


def filing_context(catalog, code, period):
    position = int(period[:4]) * 4 + int(period[-1]) - 1
    today = datetime.now(CHINA).date().isoformat()
    with catalog.connection() as db:
        docs = db.execute('''SELECT docs.*, facts.org, facts.revenue, facts.industry, facts.profit, facts.cash,
            facts.inventory, facts.receivables FROM periodic_disclosures docs
            JOIN market_facts facts USING(issuer,year,kind,document_id)
            WHERE docs.code=? AND docs.date<=? AND facts.version=? AND docs.year BETWEEN ? AND ?''',
                          (code, today, VERSION, position // 4 - 2, position // 4)).fetchall()
    anchors = [doc for doc in docs if index(doc['year'], doc['kind']) == position]
    if len(anchors) != 1:
        raise MarketUnavailable('本期目录与公开三表未唯一匹配，请重新查询。')
    anchor = anchors[0]
    return {index(doc['year'], doc['kind']): dict(doc) for doc in docs
            if (doc['issuer'], doc['org']) == (anchor['issuer'], anchor['org']) and index(doc['year'], doc['kind']) <= position}


def product_review(catalog, code, period):
    docs = filing_context(catalog, code, period)
    position = max(docs)
    anchor = docs[position]
    symbol = anchor['board'].upper() + code
    rows = payload(f'{BASE}/PageAjax?code={symbol}').get('zygcfx')
    if not isinstance(rows, list) or not rows:
        raise MarketUnavailable('没有可核对的产品分项，请查看本期原文。')

    def period_end(number):
        return f'{number // 4}-{END[KINDS[number % 4]]}'

    financial = not anchor['industry'] or bool(re.search('银行|保险|证券|金融|信托|期货', anchor['industry']))
    grouped = product_rows(rows, symbol, financial)
    if period_end(position) not in grouped and position % 4 in (0, 2):
        position -= 1
    source = docs.get(position)
    products = grouped.get(period_end(position))
    if not source or not products or source['date'] > anchor['date'] or source['board'] != anchor['board']:
        raise MarketUnavailable('本期缺少产品明细或对应公告，未引用其他期间替代。')
    prior = docs.get(position - 4)
    previous = grouped.get(period_end(position - 4), {}) if prior and prior['date'] <= anchor['date'] else {}
    result = breakdown(products, previous, source['revenue'])
    if not result['rows']:
        raise MarketUnavailable('产品项目有重复或金额异常，无法直接拆解。')
    return dict(result, period=period_key(position), requested=period, symbol=symbol, code=code, financial=financial,
                document=anchor['document_id'], url=source['url'], prior_url=prior['url'] if previous else None,
                prior_period=period_key(position - 4), retrieved=datetime.now(CHINA).isoformat(timespec='seconds'))
