"""Read bounded, issuer-verified operating disclosures without importing user reports."""

import re
from contextlib import closing
from datetime import date, timedelta
from functools import lru_cache

import pypdfium2 as pdfium

from app.market import MarketUnavailable, belongs, disclosure_row, download_annual
from app.preview import RENDER_LOCK
from app.product_review import filing_context


OPERATIONS = re.compile('经营数据|经营情况简报|产销快报|产销数据|生产经营情况|主要运营数据')
ORDER = re.compile('新签合同|在手订单|重大合同|中标|签订.{0,12}合同|合同.{0,6}(?:进展|终止)|重大项目|订单|签约')
PROJECT = re.compile('扩产|扩建|投产|试生产|达产|投资建设|产能|项目.{0,10}(?:建设|进展|延期|终止|投建|投资|开工)')
EXCLUDE = re.compile('股份认购|募集资金|会计政策|担保|股权激励|法律意见|证券发行|股东大会|可转债|关联交易预计|章程|非经营性资金')
PERIOD = {
    'q1': r'(?:第?[一1]季度|1[-至—]3月)', 'h1': r'(?:半年度|上半年|1[-至—]6月|前[二2]季度|半年报)',
    'q3': r'(?:前?[三3]季度|第[三3]季度|1[-至—]9月)', 'annual': r'(?:年?度|全年|1[-至—]12月|报)',
}
PRICE_UNIT = r'(?:美元|港元|欧元|万元|元)/(?:吨|千克|公斤|立方米|米|片|件|台|套|千瓦时|度|桶|辆|升)'
NUMBER = r'(?:\d{1,3}(?:,\d{3}){1,5}|\d{1,16})(?:\.\d{1,8})?'
LINE = re.compile(rf'([^\s]{{1,42}})\s+({NUMBER})\s+({NUMBER})(?:\s+([+-]?{NUMBER})[%％]?)?')
CONTRACT = re.compile(rf'新签合同总额[（(](亿元|万元|元)\s*(?:RMB)?[）)]\s+({NUMBER})\s+([+-]?{NUMBER})[%％]')
VOLUME = re.compile(r'产量[（(](万吨|吨|万件|件|万辆|辆|万台|台)[）)](?:\d{4}年[^销量]{0,16})?销量[（(]\1[）)]')
DIRECT = {
    'supply': re.compile('自给率|自有矿|自产原料|海外产能|海外供给|进口依赖|出口政策|出口配额|出口关税|出口限制|贸易壁垒|供应商集中|前五名供应商|长协价格|国际市场价格|原料单耗|单位耗用量'),
    'moat': re.compile('前五名客户|客户集中|核心竞争力|客户认证|特许经营|提价|续约率|复购率|专利壁垒|市场占有率|研发投入占比|关联方占用|资金占用|内部控制缺陷'),
    'order': re.compile('新签合同|在手订单|合同金额|中标金额|签约金额|合同总价|订单金额|中标通知书|订单需求|合同履行|合同终止|签订.{0,12}合同|框架协议|已交付|已完成验收'),
    'project': re.compile('产能利用率|扩建|扩产|达产|投产|试生产|投资建设|项目总投资|设计产能|项目延期|项目终止|开工建设'),
    'prices': re.compile('市场均价|采购均价|销售均价|原材料价格|原料价格|均价.{0,12}元/|采购价格|产品价格|单位成本'),
    'demand': re.compile('在手合同|下游需求|市场需求|订单增长|订单量|销售量|开工率|产销率|去库存|库存量'),
}


def compact(value):
    return re.sub(r'\s+', '', value).replace('％', '%')


def matches_period(text, filing):
    year = str(filing['year'])
    return bool(re.search(year + '年' + PERIOD[filing['kind']], compact(text)) or
                filing['kind'] == 'h1' and year + '半年度报告' in compact(text))


def classify(title):
    if EXCLUDE.search(title):
        return None
    if OPERATIONS.search(title):
        return 'operations'
    if ORDER.search(title):
        return 'order'
    if PROJECT.search(title):
        return 'project'


def stage(topic, text):
    if topic not in ('order', 'project'):
        return '原文线索'
    if re.search('终止|取消|解除合同|中止|暂停|停产|延期|延迟', text):
        return '中止或变更线索'
    if re.search('预计|尚未|未能|未达产|未投产|未签|未中标|未交付|尚无|不代表|不构成|并非|计划|拟|有望|意向|框架|可能|不确定|候选人|尚需|力争|建设期|审议通过', text):
        return '计划或有条件，未确认兑现'
    if topic == 'project':
        if re.search('试生产|试投产|试运行', text):
            return '试产线索，非达产'
        if re.search('已达产|已实现达产|正式达产', text):
            return '达产披露'
        if re.search('已投产|已投入生产|正式投产|已建成投产', text):
            return '投产披露，非达产'
        if re.search('在建|正在建设|已开工', text):
            return '在建线索'
        return '产能或项目线索'
    if re.search('已履行完毕|已完成验收|已交付', text):
        return '履约线索，仍查收款'
    if re.search('新签合同|已签订|已签署|正式签订|签署了|签订了', text):
        return '签约线索，非收入'
    if '中标' in text:
        return '中标线索，非签约'
    return '订单线索，待核合同'


@lru_cache(maxsize=24)
def public_pages(url, document, limit):
    data = download_annual({'id': document, 'url': url})
    pages = []
    try:
        with RENDER_LOCK, pdfium.PdfDocument(data) as pdf:
            total = len(pdf)
            for number in range(min(total, limit)):
                with closing(pdf[number]) as page, closing(page.get_textpage()) as text:
                    pages.append(text.get_text_bounded()[:16000])
    except Exception as error:
        raise MarketUnavailable('公告文字层不可读。') from error
    return tuple(pages), total


def verified_cover(pages, code, filing=None):
    if not pages:
        return False
    separated = re.sub(r'(?<=\d)[ \t]+(?=20\d\d[ \t]*年)', '\n', pages[0][:1800])
    cover = re.sub(r'[ \t]+', '', separated)
    codes = set(re.findall(r'(?:证券代码|股票代码|公司代码|A股代码)[：:]?\s*(\d{6})(?!\d)', cover))
    if not codes and filing and filing.get('board') == 'bj':
        codes = set(re.findall(r'(?m)^[ \t]*(\d{6})[ \t\r]*$', pages[0][:1800]))
        if not filing.get('name') or compact(filing['name']) not in cover:
            return False
    return codes == {code}


def verified_listing(pages, cover, filing):
    name = compact(filing.get('name') or '')
    code = filing['disclosed_code']
    if not name or re.search(r'(?:证券|股票|公司|A股)代码[：:]?\d|(?<!\d)\d{6}(?!\d)', cover):
        return False
    rows = set()
    for page in pages[:18]:
        if '股票代码' not in compact(page):
            continue
        lines = [compact(line) for line in page.splitlines()]
        if cover:
            names = [line.split('公司的中文名称', 1)[1].lstrip('：:') for line in lines if line.startswith('公司的中文名称')]
            if len(names) != 1 or not names[0].endswith('有限公司') or names[0] not in cover:
                continue
        for line in lines:
            match = re.match(r'股票简称[：:]?(.+?)股票代码[：:]?(\d{6})(?!\d)', line)
            if not match:
                match = re.match(r'A股(?:上海|深圳|北京)证券交易所(.+?)(\d{6})(?!\d)', line)
            if match:
                rows.add(match.groups())
    return rows == {(name, code)}


def verified_year(pages, filing):
    if not pages:
        return False
    cover = pages[0].replace('代碼', '代码').replace('證券', '证券')
    code = filing['disclosed_code']
    depth = 3 if compact(cover) else 7
    if not verified_cover([cover], code, filing):
        codes = set(re.findall(r'(?<!\d)\d{6}(?!\d)', cover))
        if codes and codes != {code}:
            return False
        inside = (len(pages) > 1 and not codes and not re.search(r'(?:证券|股票|公司|A股)代码|有限公司', compact(cover))
                  and re.search(r'公司代码[：:]?\d{6}公司简称', compact(pages[1]))
                  and re.search(r'20\d\d年?年度报告', compact(pages[1])) and verified_cover([pages[1]], code, filing))
        decorated = (codes == {code} and '股票代码' in compact(cover) and
                     re.search(rf'(?<!\d){code}\.(?:SH|SZ|BJ)\b', cover, re.I) and
                     re.search(rf'(?<!\d){filing["year"]}\s+ANNUAL\s+REPORT\b', cover, re.I))
        if inside or decorated:
            if not verified_listing(pages[1:18], '', filing):
                return False
            depth = 7
        elif not verified_listing(pages, compact(cover), filing):
            return False
    title = compact(''.join(pages[:depth])).replace('報告', '报告')
    years = set(re.findall(r'(20\d\d)年?年度报告|年度报告(20\d\d)', title))
    return {before or after for before, after in years} == {str(filing['year'])}


def snippets(pages):
    result = []
    for topic, pattern in DIRECT.items():
        candidates = []
        for page, text in enumerate(pages, 1):
            for sentence in re.split('[。；！？]', compact(text)):
                match = pattern.search(sentence)
                if not match or len(sentence) < 9 or re.search('目录|详见本报告|不适用|未发生对公司|常用词语释义', sentence):
                    continue
                start = max(0, match.start() - 48)
                end = match.end() + 85
                excerpt = sentence[start:end].rstrip('（(，、：')
                if '公告编号' in excerpt or '本公司董事会' in excerpt:
                    continue
                score = int(bool(re.search(r'\d(?:[.,\d]*)(?:万|亿|元|%|吨|台|件|套)', excerpt))) * 2
                score += int(bool(re.search('已投产|试生产|中标金额|合同金额|新签合同|订单需求|正式投产|终止|延期', excerpt)))
                label = stage(topic, sentence)
                if start:
                    excerpt = '…' + excerpt
                if end < len(sentence):
                    excerpt += '…'
                candidates.append((score, dict(topic=topic, page=page, text=excerpt, stage=label)))
        result.extend(entry for _, entry in sorted(candidates, key=lambda pair: -pair[0])[:2])
    return result


def table_kind(header, year, kind):
    dated = re.findall(r'20\d\d年(?:第?[一二三四1234]季度|前[三3]季度|\d{1,2}[-至—]\d{1,2}月|上半年|半年度|年?度)', header)
    if any(not comparable_scope(label, int(label[:4]), kind) for label in dated):
        return
    if VOLUME.search(header):
        if all(label.startswith(str(year)) for label in dated):
            return 'volume'
        return
    explicit = re.search('本期价格上年同期价格', header) or re.search(
        rf'{year}年(.{{0,15}}?)(平均售价|平均进价|采购均价|销售均价).{{0,15}}?{year-1}年\1\2', header)
    if explicit and '环比' not in header and not re.search('美元|港元|欧元|万元/', header):
        labels = re.findall('主要原材料|主要原料|采购均价|平均进价|主要产品|销售均价|平均售价', header)
        if labels:
            return 'sale' if labels[-1] in ('主要产品', '销售均价', '平均售价') else 'purchase'


def table_rows(pages, year, kind):
    found = {}
    for page, text in enumerate(pages, 1):
        lines = [line.strip() for line in text.splitlines() if line.strip()]
        mode = None
        for position, line in enumerate(lines):
            match = LINE.fullmatch(line)
            if not match:
                mode = None
                continue
            if not mode:
                header = []
                for previous in reversed(lines[max(0, position - 9):position]):
                    if LINE.fullmatch(previous):
                        break
                    header.insert(0, compact(previous))
                heading = ''.join(header)
                mode = table_kind(heading, year, kind)
                units = set(re.findall(PRICE_UNIT, heading))
                unit = next(iter(units)) if len(units) == 1 else '单位见原表'
            if not mode or re.search('合计|小计|总计|其中|其他|抵销', match[1]) or not re.search('[a-zA-Z一-鿿]', match[1]):
                continue
            name = match[1]
            key = mode, name
            if key in found:
                found[key] = None
                continue
            found[key] = None
            current, prior, third = [float(value.replace(',', '')) if value else None for value in match.groups()[1:]]
            if max(current, prior, abs(third or 0)) > 1e15:
                continue
            if mode == 'volume':
                if line.endswith(('%', '％')):
                    continue
                volume_unit = VOLUME.search(heading)[1]
                revenue = third * 10000 if third is not None and third >= 0 and re.search('(?:营业收入|销售金额)[（(]万元[）)]', heading) else None
                entry = dict(name=name, page=page, unit=volume_unit, output=current, sales=prior, revenue=revenue,
                             sold_rate=prior / current * 100 if current > 0 else None)
            else:
                if prior <= 0 or current <= 0 or (third is None and line.endswith(('%', '％'))):
                    continue
                change = (current / prior - 1) * 100
                if third is not None and (not re.search('变动比率|同比|增减', heading) or abs(change - third) > .1):
                    continue
                entry = dict(name=name, page=page, unit=unit, current=current, prior=prior, change=change)
            found[key] = entry
    return {category: [item for (kind, _), item in found.items() if kind == category and item][:20]
            for category in ('sale', 'purchase', 'volume')}


def review_documents(market, filing):
    end = date.fromisoformat(filing['date'])
    start = end - timedelta(days=183)
    stock = dict(code=filing['code'], orgId=filing['issuer'])
    try:
        rows, complete = market.query(stock, start.isoformat(), end.isoformat(), max_pages=4)
    except MarketUnavailable:
        return [], 'unavailable', 0
    candidates = {}
    for raw in rows:
        row = disclosure_row(raw)
        if not row or not belongs(raw, stock) or not start.isoformat() <= row['date'] <= end.isoformat():
            continue
        topic = classify(row['title'])
        if topic:
            candidates[row['id']] = dict(row, topic=topic, exact=matches_period(row['title'], filing))
    ordered = sorted(candidates.values(), key=lambda item: (item['date'], int(item['id'])), reverse=True)
    chosen = []
    for topic in ('operations', 'project', 'order'):
        group = [item for item in ordered if item['topic'] == topic]
        if topic == 'operations':
            group = [item for item in group if item['exact'] or not re.search(r'20\d\d年', compact(item['title']))]
            group.sort(key=lambda item: not item['exact'])
        if group:
            chosen.append(group[0])
    chosen.extend(item for item in ordered if item not in chosen and item['topic'] != 'operations')
    return chosen[:4], 'scanned' if complete else 'partial', len(ordered)


def volume_comparison(current, previous):
    prices = {item['name']: item for item in current.get('sale', [])}
    older = {item['name']: item for item in previous.get('volume', [])}
    for row in current.get('volume', []):
        base = older.get(row['name'])
        if not base or base['unit'] != row['unit'] or base['sales'] <= 0:
            continue
        row.update(previous_sales=base['sales'], prior_page=base['page'], sales_change=(row['sales'] / base['sales'] - 1) * 100)
        price = prices.get(row['name'])
        if not price or price['unit'] != '元/' + row['unit'].removeprefix('万'):
            continue
        scale = 10000 if row['unit'].startswith('万') else 1
        if not all(item.get('revenue') and abs(item['sales'] * scale * price[key] / item['revenue'] - 1) <= .005
                   for item, key in [(row, 'current'), (base, 'prior')]):
            continue
        volume = (row['sales'] - base['sales']) * scale * price['prior']
        pricing = (price['current'] - price['prior']) * scale * row['sales']
        change = row['revenue'] - base['revenue']
        row['bridge'] = dict(volume=round(volume, 2), price=round(pricing, 2), change=round(change, 2),
                             residual=round(change - volume - pricing, 2), price_page=price['page'])


def comparable_scope(text, year, kind):
    text = compact(text)
    full = {'q1': '第?[一1]季度|1[-至—]3月', 'h1': '半年度|上半年|1[-至—]6月',
            'q3': '前[三3]季度|1[-至—]9月', 'annual': '年?度|全年|1[-至—]12月'}[kind]
    return bool(re.search(f'{year}年(?:{full})', text) and not re.search(f'{year}年(?:第[三四34]季度|7[-至—]9月|10[-至—]12月)', text))


def contract_total(pages):
    matches = []
    for page, text in enumerate(pages, 1):
        for match in CONTRACT.finditer(text):
            header = compact(text[max(0, match.start() - 48):match.start()])
            if not header.endswith(('比上年同期增长', '同比增长', '同比增减')):
                continue
            amount = float(match[2].replace(',', '')) * {'亿元': 1e8, '万元': 1e4, '元': 1}[match[1]]
            growth = float(match[3].replace(',', ''))
            if 0 < amount <= 1e16 and -100 <= growth <= 1e5:
                matches.append(dict(page=page, amount=amount, growth=growth))
    return matches[0] if len(matches) == 1 else None


def prior_operations(market, filing, source, prior, pages):
    if not prior or prior['date'] >= filing['date'] or not comparable_scope(pages[0], filing['year'], filing['kind']):
        return
    selected, coverage, _ = review_documents(market, prior)
    if coverage != 'scanned':
        return
    old = next((item for item in selected if item['topic'] == 'operations' and item['exact']), None)
    if not old:
        return
    try:
        earlier, _ = public_pages(old['url'], old['id'], 6)
    except MarketUnavailable:
        return
    if not verified_cover(earlier, old['disclosed_code']) or not comparable_scope(earlier[0][:1000], prior['year'], prior['kind']):
        return
    volume_comparison(source['tables'], table_rows(earlier, prior['year'], prior['kind']))
    source['prior_url'] = old['url']


def event_timeline(rows, stock, start, end):
    events = {}
    for raw in rows:
        item = disclosure_row(raw)
        if not item or not belongs(raw, stock) or not start <= item['date'] <= end:
            continue
        title = compact(item['title'])
        topic = classify(title)
        if topic not in ('order', 'project'):
            continue
        name = re.search('《([^《》]{6,70}(?:合同|协议))》|关于([^，。]{5,60}?项目)(?:的|进展|延期|终止|投产|试生产|达产|开工)', title)
        group = (name[1] or name[2]) if name else ''
        if group and re.search('多个|部分|若干|重大项目$|及其他|两个|个项目|相关项目', group):
            group = ''
        if re.search('终止|暂停|延期|取消|解除|中止|延迟', title):
            label = '变更或中止'
        elif re.search('拟|意向|框架|候选|预计|计划|尚未', title):
            label = '拟议或附条件'
        else:
            label = next((term for term in ('试生产', '试投产', '达产', '投产', '开工', '中标', '签订', '签署', '履行完毕', '验收', '回款') if term in title), '进展待查')
        events[item['id']] = dict(item, group=group, label=label)
    return sorted(events.values(), key=lambda event: (event['date'], int(event['id'])))


def timeline(market, filing):
    end = date.fromisoformat(filing['date'])
    start = end - timedelta(days=730)
    stock = dict(code=filing['code'], orgId=filing['issuer'])
    try:
        rows, complete = market.query(stock, start.isoformat(), end.isoformat(), max_pages=10)
    except MarketUnavailable:
        return dict(status='unavailable', events=[])
    events = event_timeline(rows, stock, start.isoformat(), end.isoformat())
    return dict(status='scanned' if complete and len(events) <= 60 else 'partial', events=events[-60:])


def operations_review(catalog, market, code, period, *, include_timeline=False):
    docs = filing_context(catalog, code, period)
    filing = docs[max(docs)]
    selected, coverage, count = review_documents(market, filing)
    selected.append(dict(id=filing['document_id'], title=filing['title'], url=filing['url'], date=filing['date'],
                         topic='filing', exact=True, disclosed_code=filing['disclosed_code']))
    sources = []
    for item in selected:
        limit = 45 if item['topic'] == 'filing' else 6
        source = dict(item, status='unreadable', excerpts=[], tables={})
        sources.append(source)
        try:
            pages, total = public_pages(item['url'], item['id'], limit)
        except MarketUnavailable:
            continue
        if item['topic'] == 'filing' and filing['kind'] == 'annual':
            verified = verified_year(pages, filing)
        else:
            verified = verified_cover(pages, item['disclosed_code'], filing if item['topic'] == 'filing' else None)
            if verified and item['topic'] == 'filing':
                verified = matches_period(pages[0], filing)
        if not verified:
            source['status'] = 'unverified'
            continue
        source.update(status='read', pages=len(pages), total=total, excerpts=snippets(pages))
        if item['topic'] == 'operations' and item['exact'] and comparable_scope(pages[0][:1000], filing['year'], filing['kind']):
            source['tables'] = table_rows(pages, filing['year'], filing['kind'])
            source['contracts'] = contract_total(pages)
            if source['tables']['volume'] and coverage == 'scanned':
                prior_operations(market, filing, source, docs.get(max(docs) - 4), pages)
    return dict(code=code, requested=period, document=filing['document_id'], cutoff=filing['date'],
                timeline=timeline(market, filing) if include_timeline else None,
                coverage=coverage, count=count, sources=sources)
