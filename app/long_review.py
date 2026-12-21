"""Issuer-bound annual snapshots, capital allocation and independent risk checks."""

import json
import math
import re
from datetime import date, datetime
from urllib.parse import urlencode

from app.annual_comparison import Incomparable, annual_pairs, pair
from app.annual_comparison import eligible
from app.annual_evidence import management_plans, reported_sales, settle_plans
from app.market import CHINA, MarketUnavailable, annual_title, belongs, disclosure_row, payload
from app.market_facts import BASE
from app.operations import public_pages, verified_year
from app.product_review import filing_context


FIELDS = {
    'GINCOME': {'revenue': 'TOTAL_OPERATE_INCOME', 'cost': 'OPERATE_COST', 'profit': 'PARENT_NETPROFIT',
                'core': 'DEDUCT_PARENT_NETPROFIT', 'net': 'NETPROFIT', 'research': 'RESEARCH_EXPENSE',
                'interest': 'FE_INTEREST_INCOME', 'credit': 'CREDIT_IMPAIRMENT_INCOME',
                'impairment': 'ASSET_IMPAIRMENT_INCOME', 'eps': 'BASIC_EPS'},
    'GBALANCE': {'assets': 'TOTAL_ASSETS', 'debt': 'TOTAL_LIABILITIES', 'equity': 'TOTAL_EQUITY',
                 'parent': 'TOTAL_PARENT_EQUITY', 'funds': 'MONETARYFUNDS', 'short': 'SHORT_LOAN',
                 'long': 'LONG_LOAN', 'receivables': 'ACCOUNTS_RECE', 'inventory': 'INVENTORY',
                 'payable': 'ACCOUNTS_PAYABLE', 'cip': 'CIP', 'fixed': 'FIXED_ASSET', 'goodwill': 'GOODWILL',
                 'development': 'DEVELOP_EXPENSE', 'retained': 'UNASSIGN_RPOFIT', 'reserve': 'SURPLUS_RESERVE'},
    'GCASHFLOW': {'cash': 'NETCASH_OPERATE', 'capex': 'CONSTRUCT_LONG_ASSET', 'collected': 'SALES_SERVICES',
                  'depreciation': 'FA_IR_DEPR', 'acquisition': 'OBTAIN_SUBSIDIARY_OTHER',
                  'borrow': 'RECEIVE_LOAN_CASH', 'repayment': 'PAY_DEBT_CASH', 'cash_profit': 'NETPROFIT'},
}
EVENTS = {'收购重组': '收购|重大资产重组', '项目进度': '投产|扩产|项目延期|项目终止', '回购': '回购股份|股份回购',
          '激励': '股权激励|限制性股票', '减持': '减持', '融资': '发行股票|发行可转换|向特定对象发行',
          '审计变更': '变更会计师|改聘会计师', '关联交易': '关联交易'}


def number(value):
    return type(value) in (float, int) and math.isfinite(value) and abs(value) <= 1e18


def valid_day(value):
    try:
        return date.fromisoformat(str(value)[:10]).isoformat()
    except ValueError:
        return ''


def prepare_statement_history(catalog):
    with catalog.connection() as db:
        db.executescript('''
            CREATE TABLE IF NOT EXISTS long_statement_snapshots (
                issuer TEXT NOT NULL, code TEXT NOT NULL, table_name TEXT NOT NULL,
                report_date TEXT NOT NULL, org TEXT NOT NULL, notice TEXT NOT NULL,
                update_date TEXT NOT NULL, observed TEXT NOT NULL, values_json TEXT NOT NULL,
                PRIMARY KEY (issuer,code,table_name,report_date,observed));
            CREATE INDEX IF NOT EXISTS long_statement_asof
                ON long_statement_snapshots(issuer,code,table_name,report_date,update_date,observed);
        ''')


def store_statement_history(catalog, anchor, table, fields, rows, today, observed):
    candidates = {}
    conflicts = set()
    for item in rows:
        report = valid_day(item.get('REPORT_DATE'))
        notice = valid_day(item.get('NOTICE_DATE'))
        updated = valid_day(item.get('UPDATE_DATE'))
        if (str(item.get('SECURITY_CODE')) != anchor['code'] or str(item.get('ORG_CODE')) != anchor['org'] or
                not report.endswith('-12-31') or not report < notice <= today or not updated or updated > today or
                any(item.get(key) is not None and not number(item[key]) for key in fields.values())):
            continue
        values = {key: item.get(field) for key, field in fields.items()}
        key = (report,updated)
        encoded = json.dumps(values, allow_nan=False, separators=(',', ':'))
        if key in candidates and candidates[key][-1] != encoded:
            conflicts.add(key)
        candidates[key] = (anchor['issuer'], anchor['code'], table, report, anchor['org'], notice, updated,
                           observed, encoded)
    saved = [item for key,item in candidates.items() if key not in conflicts]
    if saved:
        with catalog.connection() as db:
            db.executemany('INSERT OR IGNORE INTO long_statement_snapshots VALUES (?,?,?,?,?,?,?,?,?)', saved)


def asof_statement_rows(catalog, anchor, table, report_date):
    with catalog.connection() as db:
        rows = db.execute('''SELECT notice,update_date,observed,values_json FROM long_statement_snapshots
            WHERE issuer=? AND code=? AND table_name=? AND report_date=? AND org=? AND notice<? AND update_date<?
            AND substr(observed,1,10)<? ORDER BY update_date DESC,observed DESC''',
                          (anchor['issuer'],anchor['code'],table,report_date,anchor['org'],anchor['date'],anchor['date'],anchor['date'])).fetchall()
    return [dict(notice=row['notice'],update=row['update_date'],observed=row['observed'],values=json.loads(row['values_json']))
            for row in rows]


def query_rows(table, code, fields, first=None, last=None):
    clause = f'(SECURITY_CODE="{code}")'
    if first:
        clause += f"(REPORT_DATE>='{first}-01-01')(REPORT_DATE<='{last}-12-31')"
    params = dict(reportName=table, columns=','.join(['SECURITY_CODE', *fields]), pageSize=60, pageNumber=1,
                  source='WEB', client='WEB', filter=clause)
    result = payload(BASE + urlencode(params)).get('result') or {}
    rows = result.get('data')
    if not isinstance(rows, list) or not rows or len(rows) != result.get('count') or any(
            not isinstance(row, dict) or row.get('SECURITY_CODE') != code for row in rows):
        raise MarketUnavailable('历史表缺失、代码冲突或分页未完成。')
    return rows


def statements(anchor, first, last, today, catalog=None):
    years = {year: dict(year=year, notices={}, updates={}) for year in range(first, last+1)}
    issues = []
    observed = datetime.now(CHINA).isoformat(timespec='seconds')
    if catalog:
        prepare_statement_history(catalog)
    for table, fields in FIELDS.items():
        try:
            rows = query_rows('RPT_F10_FINANCE_' + table, anchor['code'],
                              ['ORG_CODE', 'REPORT_DATE', 'NOTICE_DATE', 'UPDATE_DATE', *fields.values()], first, last)
        except MarketUnavailable:
            issues.append(table + ' 未完整取得')
            continue
        if catalog:
            store_statement_history(catalog,anchor,table,fields,rows,today,observed)
        current = {}
        for item in rows:
            day = valid_day(item.get('REPORT_DATE'))
            if not day.endswith('-12-31') or int(day[:4]) not in years:
                continue
            current.setdefault(day,[]).append(item)
        for year, row in years.items():
            report_date = f'{year}-12-31'
            items = current.get(report_date,[])
            selected_conflict = False
            if catalog:
                versions = asof_statement_rows(catalog,anchor,table,report_date)
                latest_update = versions[0]['update'] if versions else None
                same_update = [version for version in versions if version['update'] == latest_update]
                conflict = len({json.dumps(version['values'],sort_keys=True) for version in same_update}) > 1
                selected = same_update[0] if same_update and not conflict else None
                selected_conflict = conflict
            else:
                eligible_items = [value for value in items
                                  if str(value.get('ORG_CODE')) == anchor['org'] and
                                  report_date < valid_day(value.get('NOTICE_DATE')) < anchor['date'] and
                                  valid_day(value.get('UPDATE_DATE')) < anchor['date'] and
                                  valid_day(value.get('UPDATE_DATE')) <= today and
                                  not any(value.get(key) is not None and not number(value[key]) for key in fields.values())]
                item = max(eligible_items,key=lambda value:valid_day(value.get('UPDATE_DATE')),default=None)
                latest_update = valid_day(item.get('UPDATE_DATE')) if item else ''
                latest_versions = [value for value in eligible_items if valid_day(value.get('UPDATE_DATE')) == latest_update]
                duplicate_conflict = len({json.dumps({key:value.get(field) for key,field in fields.items()},sort_keys=True)
                                          for value in latest_versions}) > 1
                selected_conflict = duplicate_conflict
                notice = valid_day(item.get('NOTICE_DATE')) if item else ''
                updated = valid_day(item.get('UPDATE_DATE')) if item else ''
                valid = item and not duplicate_conflict
                selected = dict(notice=notice,update=updated,observed='',values={key:item.get(field) for key,field in fields.items()}) if valid else None
            if selected_conflict:
                row['reason'] = ('同一数据更新时间存在不同本机快照' if catalog else '同一数据更新时间存在冲突记录')
            if not selected:
                row['reason'] = row.get('reason') or ('报告时点前无本机留存版本' if catalog else '主体、披露日或更新日未确认')
                item = max(items,key=lambda value:valid_day(value.get('UPDATE_DATE')),default=None)
                if item and str(item.get('ORG_CODE')) == anchor['org']:
                    row.setdefault('latest',{}).update({key:item.get(field) for key,field in fields.items()})
                    row.setdefault('latest_updates',{})[table] = valid_day(item.get('UPDATE_DATE'))
                continue
            row['notices'][table] = selected['notice']
            row['updates'][table] = selected['update']
            row.setdefault('observed',{})[table] = selected['observed']
            row['source_timing'] = '本机观察及来源更新时间均早于所选公告日'
            row.update(selected['values'])
    for year, row in years.items():
        if 'reason' not in row:
            if len(row['notices']) != 3 or not all(number(row.get(key)) for key in ('profit','revenue','assets','debt','equity')):
                row['reason'] = '三表或核心金额不齐'
            elif abs(row['assets'] - row['debt'] - row['equity']) > 1:
                row['reason'] = '资产与负债权益不平'
            elif number(row['cash_profit']) and number(row['net']) and abs(row['cash_profit'] - row['net']) > 1:
                row['reason'] = '现金调节表与利润表净利润不同'
            elif anchor['kind'] == 'annual' and anchor['year'] == year and any(
                    anchor.get(key) is not None and row.get(key) != anchor[key] for key in ('revenue','profit','cash')):
                row['reason'] = '本期金额与已匹配版本有差异'
        if 'reason' not in row:
            row['revised'] = max(row['updates'].values()) > anchor['date']
    return list(years.values()), issues


def reconcile_annual_sources(catalog, anchor, rows):
    with catalog.connection() as db:
        documents = {}
        for item in db.execute('''SELECT * FROM annual_versions
            WHERE issuer=? AND date<=? ORDER BY year,date,CAST(document_id AS INTEGER)''',(anchor['issuer'],anchor['date'])):
            documents.setdefault(item['year'],[]).append(dict(item))
    for row in rows:
        has_statement_values = all(number(row.get(key)) for key in ('revenue','core','cash'))
        can_use_standalone = not has_statement_values and row.get('reason') in ('报告时点前无本机留存版本','三表或核心金额不齐')
        candidates = documents.get(row['year'],[])
        original = [item for item in candidates if eligible(item,row['year'])]
        document = original[0] if len(original) == 1 else None
        if not document:
            row['source_status'] = ('原期年报版本不唯一' if len(original) > 1 else
                                    '原期年报版本未留存或非原期披露')
            row['reason'] = row['source_status']
            continue
        try:
            pages,total = public_pages(document['url'],document['document_id'],32)
            if not verified_year(pages,document):
                raise Incomparable('原件主体或年度未确认')
            amounts,page = annual_pairs(pages,row['year'])
            parent = pair(pages[page-1],row['year'],'归属于上市公司股东的净利润|归属于本公司股东的净利润')
        except (MarketUnavailable,Incomparable) as error:
            row['source_status'] = str(error) or '年报主要会计数据不可核'
            row['reason'] = row['source_status']
            continue
        differences = {}
        for key in ('revenue','core','cash') if has_statement_values else ():
            statement = row.get(key)
            annual = amounts[key][0]
            if not number(statement) or abs(statement-annual) > 1:
                differences[key] = dict(statement=statement,annual=annual)
        if has_statement_values and parent and (not number(row.get('profit')) or abs(row['profit']-parent[0]) > 1):
            differences['profit'] = dict(statement=row.get('profit'),annual=parent[0])
        row['source_audit'] = dict(document_id=document['document_id'],date=document['date'],url=document['url'],
                                   page=page,total=total,differences=differences)
        if differences:
            row['source_status'] = '关键年度金额与原件不一致'
            row['reason'] = row['source_status']
        else:
            if can_use_standalone:
                row.update(revenue=amounts['revenue'][0],core=amounts['core'][0],cash=amounts['cash'][0],source_only=True)
                if parent:
                    row['profit'] = parent[0]
                row.pop('reason',None)
            row['source_status'] = ('原年报单年金额已核实；完整历史三表缺失' if row.get('source_only') else
                                    f"原件关键金额一致；{row['reason']}" if row.get('reason') else
                                    '四项关键金额与年报同页复核一致' if parent else
                                    '收入、扣非和经营现金与年报同页复核一致；归母比较行未识别')


def long_checks(rows):
    checks = []
    def add(year, group, title, evidence, check):
        checks.append(dict(year=year, group=group, title=title, evidence=evidence, check=check))

    for index, row in enumerate(rows):
        if ('reason' in row or row.get('revised') or row.get('source_only') or not index or
                'reason' in rows[index-1] or rows[index-1].get('revised') or rows[index-1].get('source_only')):
            continue
        prior = rows[index-1]
        year = row['year']
        if year != prior['year'] + 1:
            continue
        def present(*keys):
            return all(number(item.get(key)) for item in (row, prior) for key in keys)

        if present('funds') and number(row.get('interest')) and number(row.get('short')) and row['assets'] > 0:
            average = (row['funds'] + prior['funds']) / 2
            if average > 0:
                row['yield_proxy'] = row['interest'] / average * 100
                if min(row['funds'], row['short']) >= row['assets'] * .1 and row['yield_proxy'] < 1:
                    add(year, '资金', '存贷同时偏大，利息收入偏低', f"财务费用中利息收入 / 两端平均货币资金 {row['yield_proxy']:.2f}%，货币资金、短借均不低于资产的 10%。",
                        '查受限资金、票据保证金和不同币种，不能把这个比例当存款利率。')
        if min(row['revenue'], prior['revenue']) > 0:
            scale = row['revenue'] / prior['revenue']
            for key, label in [('receivables','应收账款'),('inventory','存货')]:
                if present(key) and prior[key] > 0 and row[key] > prior[key] and row[key]/prior[key] - scale >= .15:
                    excess = row[key] - prior[key] * scale
                    add(year, '周转', label + '增速高收入至少 15 个百分点', f'若按营收同比例变化，期末{label}应少 {excess/1e8:.2f} 亿元。',
                        '查账龄迁徙、关联销售与期后回款。' if key == 'receivables' else '查产成品、跌价计提和期后售价。')
            if present('collected','receivables') and row['receivables'] > prior['receivables'] and row['collected'] < prior['collected'] * scale:
                add(year, '收现', '应收增加且销售收现占比下滑', f"销售收现相对上年收入占比少 {(prior['collected']*scale-row['collected'])/1e8:.2f} 亿元。", '核对含税收款、预收和票据结算，区分信用扩张和季节性。')
        if present('payable','cost') and min(row['cost'],prior['cost']) > 0 and number(row.get('cash')):
            extra = row['payable'] - prior['payable'] * row['cost']/prior['cost']
            if extra >= row['cash'] > 0:
                add(year, '付款', '应付压力情景下现金转为非正', f"结清超过成本增幅的应付后余 {(row['cash']-extra)/1e8:.2f} 亿元。", '核实付款条件，时点余额不是现金流入金额。')
        if present('development','profit','research') and row['development']-prior['development'] >= row['profit']-prior['profit'] > 0:
            add(year,'研发','开发支出余额增量不低于归母增量', f"开发支出净增 {(row['development']-prior['development'])/1e8:.2f} 亿元。", '查新增资本化、转无形资产和摊销；净增不是资本化发生额。')
        if (index >= 2 and not rows[index-2].get('reason') and not rows[index-2].get('revised') and
                not rows[index-2].get('source_only') and present('cip','fixed') and
                number(rows[index-2].get('cip')) and row['cip'] > prior['cip'] > rows[index-2]['cip'] and
                row['fixed'] <= prior['fixed']):
            add(year,'扩产','在建连续增加，固定资产净额未增加', f"期末在建 {row['cip']/1e8:.2f} 亿元。", '查项目预算、进度、减值和折旧，不能仅凭净额判断推迟转固。')
        if present('goodwill') and row['goodwill'] > 0 and row['goodwill'] > row['equity'] * .2 and row['profit'] < prior['profit']:
            add(year,'并购','商誉占权益超过 20% 且盈利下降', f"商誉 {row['goodwill']/1e8:.2f} 亿元。", '用资产组预测、折现率和业绩补偿核实减值风险。')
    return checks


def performance(rows):
    run = []
    for row in reversed(rows):
        if 'reason' in row or row.get('revised') or row.get('source_only') or run and row['year'] != run[-1]['year'] - 1:
            break
        run.append(row)
    result = dict(count=len(run))
    if len(run) < 2:
        return result
    newest, oldest = run[0], run[-1]
    result.update(first=oldest['year'], last=newest['year'])
    if all(number(item.get(key)) for item in run for key in ('cash','capex','net')) and all(item['capex'] >= 0 for item in run):
        free = [item['cash'] - item['capex'] for item in run]
        result.update(positive=sum(value > 0 for value in free), free=sum(free), net=sum(item['net'] for item in run),
                      cash=sum(item['cash'] for item in run), excluding_best=sum(free)-max(free))
    return result


def expectations(anchor, today):
    fields = ['SECURITY_NAME_ABBR','RATING_ORG_NUM',*[f'{field}{index}' for index in range(1,5) for field in ('YEAR','YEAR_MARK','EPS')]]
    rows = query_rows('RPT_WEB_RESPREDICT', anchor['code'], fields)
    if len(rows) != 1 or rows[0].get('SECURITY_NAME_ABBR') != anchor['name']:
        raise MarketUnavailable('预测主体未唯一匹配')
    entry = rows[0]
    estimates = []
    for index in range(1,5):
        year, eps = str(entry.get(f'YEAR{index}')), entry.get(f'EPS{index}')
        if entry.get(f'YEAR_MARK{index}') == 'E' and number(eps) and re.fullmatch('20[0-9]{2}', year) and int(today[:4]) <= int(year) <= int(today[:4])+3:
            estimates.append(dict(year=int(year), eps=eps))
    if not estimates or len({item['year'] for item in estimates}) != len(estimates):
        raise MarketUnavailable('未取得可辨认的预测年度')
    return dict(observed=today, ratings=entry.get('RATING_ORG_NUM'), estimates=estimates)


def capital_events(market, anchor, first):
    stock = dict(code=anchor['code'], orgId=anchor['issuer'])
    results = {}
    partial = False
    queries = 0
    query_limit = 64

    def search(start, end, category):
        nonlocal queries, partial
        if queries >= query_limit:
            partial = True
            return []
        queries += 1
        try:
            raw, complete = market.query(stock,start,end,category=category,max_pages=4)
        except MarketUnavailable:
            partial = True
            return []
        if complete:
            return raw
        if start == end:
            partial = True
            return raw
        left = date.fromisoformat(start)
        right = date.fromisoformat(end)
        middle = left + (right-left)//2
        if middle < left or middle >= right:
            partial = True
            return raw
        return search(start,middle.isoformat(),category)+search((middle+date.resolution).isoformat(),end,category)

    for category in ('category_ndbg_szsh;', ''):
        raw = search(f'{first}-01-01',anchor['date'],category)
        for entry in raw:
            item = disclosure_row(entry)
            if not item or not belongs(entry,stock) or not f'{first}-01-01' <= item['date'] <= anchor['date']:
                continue
            title = item['title']
            annual = annual_title(title,anchor['name'])
            if annual and first <= int(annual[1]) and int(annual[1]) < int(item['date'][:4]) and not re.search('子公司|关于|股东大会|摘要|债券',title):
                results[item['id']] = dict(item,group='年报',year=int(annual[1]))
            elif group := next((name for name,pattern in EVENTS.items() if re.search(pattern,title)), None):
                results[item['id']] = dict(item,group=group)
    events = sorted(results.values(),key=lambda item:(item['date'],int(item['id'])),reverse=True)
    return ([item for item in events if 'year' in item], [item for item in events if 'year' not in item][:24],
            partial, dict(queries=queries, limit=query_limit, complete=not partial,
                          start=f'{first}-01-01',end=anchor['date'],page_size=30,max_pages_per_interval=4))


def plan_history(anchor, reports, last, limit=5):
    result = []
    for year in range(last, last-limit, -1):
        candidates = [doc for doc in reports if doc['year'] == year and doc['date'] <= anchor['date']]
        record = dict(year=year, plans=[])
        result.append(record)
        if len(candidates) != 1 or not eligible(candidates[0],year):
            record['issue'] = '年报缺失、版本不唯一或非原期披露'
            continue
        doc = candidates[0]
        record.update(date=doc['date'],url=doc['url'])
        try:
            pages, _ = public_pages(doc['url'],doc['id'],130)
        except MarketUnavailable:
            record['issue'] = '原件读取失败'
            continue
        if not verified_year(pages,doc | dict(name=anchor['name'],board=anchor['board'])):
            record['issue'] = '主体或年度未确认'
            continue
        record.update(plans=management_plans(pages,year),sales=reported_sales(pages,year))
        if len(result) > 1 and not result[-2].get('issue'):
            settle_plans(record,result[-2])
    return result


def long_review(catalog, market, code, period):
    docs = filing_context(catalog,code,period)
    anchor = docs[max(docs)]
    last = max((item['year'] for item in docs.values() if item['kind'] == 'annual' and item['date'] <= anchor['date']), default=None)
    today = datetime.now(CHINA).date().isoformat()
    result = dict(code=code, requested=period, document=anchor['document_id'], observed=datetime.now(CHINA).isoformat(timespec='seconds'), cutoff=anchor['date'],
                  rows=[], checks=[], performance={}, events=[], issues=[], dividends=[])
    try:
        result['expectations'] = expectations(anchor, today)
    except MarketUnavailable:
        result['issues'].append('最新机构 EPS 快照不可核实')
    if not last:
        return result | dict(status='missing', issues=result['issues']+['无已匹配的年度基准'])
    first = last - 9
    reports, result['events'], partial, result['event_coverage'] = capital_events(market,anchor,first)
    if partial:
        result['issues'].append('公告检索有分页或来源缺口，只列最近命中项')
    result['reports'] = reports
    result['plans'] = plan_history(anchor,reports,last)
    try:
        dividends = query_rows('RPT_SHAREBONUS_DET',code,['ORG_CODE','REPORT_DATE','EX_DIVIDEND_DATE','ASSIGN_PROGRESS','IMPL_PLAN_PROFILE'],first,last)
        for item in dividends:
            day = valid_day(item.get('EX_DIVIDEND_DATE'))
            report = valid_day(item.get('REPORT_DATE'))
            if str(item.get('ORG_CODE')) == anchor['org'] and report and report < day <= anchor['date'] and item.get('ASSIGN_PROGRESS') == '实施分配':
                result['dividends'].append(dict(period=report,date=day,plan=str(item.get('IMPL_PLAN_PROFILE') or '')[:120]))
    except MarketUnavailable:
        result['issues'].append('实施分配记录未取得')
    industrial = anchor['industry'] and not re.search('银行|保险|证券|金融|信托|期货',anchor['industry'])
    if industrial:
        prepare_statement_history(catalog)
        rows, issues = statements(anchor,first,last,today,catalog)
        existing_history = sum(len(row.get('updates',{})) for row in rows)
        result['issues'].extend(issues)
        reconcile_annual_sources(catalog,anchor,rows)
        history_status = 'ready' if existing_history else 'collecting'
        result.update(rows=rows, checks=long_checks(rows), performance=performance(rows), history_status=history_status,
                      source_review_count=sum(bool(row.get('source_audit')) for row in rows))
    else:
        result['issues'].append('金融或行业未确认，不套用一般企业资金和盈利模型')
    return result | dict(status='matched' if reports or result['performance'].get('count') or result.get('source_review_count') else 'missing')
