"""Same-year public filings for testing an industry explanation, not trading relationships."""

import re
from datetime import date, datetime
from decimal import Decimal, ROUND_HALF_UP

from app.core import UNITS
from app.cycle_reading import _annual_capex, _facts, _sector
from app.filing_review import direct_cash
from app.filing_verification import identity
from app.market import ANNUAL, CHINA, PDF_BASE, PDF_PATH
from app.narrative import money
from app.periodic import assess, text_evidence


VERSION = 'chain-3'
CHAINS = {
    '光通信': (r'光模块|光通信收发模块|光收发模块|光互联解决方案', [
        ('上游', '688498', '激光器芯片', r'激光器芯片|光芯片'),
        ('同业', '300308', '光模块', r'光通信收发模块|光模块'),
        ('同业', '300502', '光模块', r'光模块|光互联解决方案'),
        ('同业', '002281', '光器件与模块', r'光模块|光器件'),
        ('下游', '000977', '服务器及算力设备', r'服务器|算力基础设施')]),
    '磷化工': (r'磷肥|磷酸一铵|磷酸二铵|磷复肥', [
        ('上游', '600141', '磷矿及磷化工', r'磷矿'),
        ('同业', '600096', '肥料与磷化工', r'磷肥|磷酸一铵|磷酸二铵'),
        ('同业', '002895', '磷复肥', r'磷肥|磷酸一铵|磷酸二铵|磷复肥'),
        ('同业', '000422', '化肥及化工', r'磷肥|磷酸二铵'),
        ('下游', '002170', '复合肥', r'复合肥|复混肥')]),
}


def _business_page(report, pattern):
    for page in text_evidence(report)[:60]:
        if not isinstance(page.get('page'), int) or page['page'] <= 0 or not page.get('id'):
            continue
        text = ''.join(page.get('text', '').split())
        if re.search('重要提示、目录和释义|重大风险提示|释义项|释义说明|常用词语释义|释义指|指本公司', text):
            continue
        for hit in re.finditer(pattern, text):
            context = text[max(0, hit.start()-90):hit.end()+90]
            if re.search('公司主要|主营|主要业务|主要产品|产品线|产品涵盖|产品主要|公司.{0,10}产品|公司.{0,12}(?:生产|销售|研发)', context):
                return page['page']


def subject(report):
    code, year, kind = identity(report)
    if not year or kind != 'annual' or not re.fullmatch(r'\d{6}', code) or not report.get('id') or report.get('interim_view'):
        return None
    if identity(report | {'disclosure': None}) != (code, year, kind):
        return None
    disclosure = report.get('disclosure') or {}
    if disclosure.get('year', year) != year or disclosure.get('kind', kind) != kind:
        return None
    if _sector(report)[0] in ('银行', '保险'):
        return None
    brief = (report.get('profile') or {}).get('company_brief') or {}
    business = (brief.get('business') or {}).get('value') or ''
    for name, (pattern, members) in CHAINS.items():
        if code in {item[1] for item in members if item[0] != '同业'}:
            continue
        if not any(item[1] == code for item in members) and not re.search(pattern, business):
            continue
        page = _business_page(report, pattern)
        if page:
            return name, code, year, page


def _pages(*pairs):
    return sorted({ref['page'] for pair in pairs for ref in pair.sources})


def _local_row(report, period):
    code, year, kind = identity(report)
    disclosure = report.get('disclosure') or {}
    if (not re.fullmatch(r'[0-9]{6}', code) or not year or not kind or (year, kind) != period or
            identity(report | {'disclosure': None}) != (code, year, kind) or not report.get('id') or
            disclosure.get('kind', kind) != kind or disclosure.get('year', year) != year):
        return None
    if kind != 'annual':
        if report['interim'].get('risky'):
            return None
        report = report | {'interim_view': assess(report, [])}
    facts = _facts(report, year)
    sales = facts.get('revenue')
    if not sales or sales.now <= 0 or sales.growth is None:
        return None
    if kind == 'annual':
        if sum(item['id'] == 'revenue' for item in report['diagnosis']['facts']) != 1:
            return None
        statement = facts.get('statement_revenue')
        if statement and statement.before is not None and (sales.now, sales.before) != (statement.now, statement.before):
            row = next(item for item in report['diagnosis']['facts'] if item['id'] == 'revenue')
            if not _matches_precision(row, sales, statement):
                return None
    sector, refs = _sector(report)
    name = disclosure.get('name') or (report.get('interim') or {}).get('name') or (
        (report.get('profile') or {}).get('short_name') or {}).get('value') or report.get('name') or code
    row = dict(code=code, name=name, sector=sector, growth=round(float(sales.growth), 2), report_id=report['id'])
    sources = sales.sources + refs
    for key, label in [('profit', 'profit_rate'), ('cashflow', 'cash_rate')]:
        pair = facts.get(key)
        if not pair or pair.before is None or (key == 'cashflow' and sector in ('银行', '保险')):
            continue
        row[label] = round(float(pair.now / sales.now * 100), 2)
        row[label + '_change'] = round(float((pair.now / sales.now - pair.before / sales.before) * 100), 2)
        sources.extend(pair.sources)
    row['sources'] = list({ref['page']: {key: ref[key] for key in ('report_id', 'page', 'evidence_id')}
                           for ref in sources}.values())
    return row, sales


def local_comparison(report, others):
    code, year, kind = identity(report)
    period = year, kind
    current = _local_row(report, period)
    if not current or not 1 <= len(others) <= 4:
        return None
    subject_row, sales = current
    seen = {code}
    rows = []
    for other in others:
        item = _local_row(other, period)
        if not item or item[0]['code'] in seen:
            return None
        seen.add(item[0]['code'])
        rows.append(item[0])
    best = max(rows, key=lambda item: item['growth'])
    gap = subject_row['growth'] - best['growth']
    benchmark = sales.before * (1 + Decimal(str(best['growth'])) / 100)
    lead = (f'本公司收入增速比所选样本最高值{("高" if gap > 0 else "低")} {abs(gap):.2f} 个百分点。'
            if gap else '本公司收入增速与所选样本最高值相同。')
    detail = (f'若按{best["name"]}的增速（{best["growth"]:+.2f}%）增长，本期收入约 {money(benchmark)}，'
              f'实际为 {money(sales.now)}，相差 {money(sales.now-benchmark)}。')
    if 'profit_rate_change' in subject_row and 'profit_rate_change' in best:
        change = Decimal(str(subject_row['profit_rate_change'])) - Decimal(str(best['profit_rate_change']))
        detail += (f'归母利润占收入比例的变动相差 {change:+.2f} 个百分点。'
                   f'保持本期收入不变，若归母利润率按该样本的幅度变化，归母利润相比实际约变化 {money(-sales.now*change/100)}。')
        if gap > 0 and change < 0:
            lead += '但归母利润占比的变化落后于该样本。'
    scope = {'annual': '全年', 'q1': '一季度', 'h1': '半年累计', 'q3': '前三季度累计'}[kind]
    return dict(scope=f'{year} 年 · {scope}', rows=[subject_row, *rows], lead=lead, detail=detail,
                notice='自选样本不自动视为同业。假设使用展示精度，不代表市场份额、行业均值或预测。')


def _matches_precision(row, sales, statement):
    unit = UNITS.get(row.get('unit'))
    if unit not in (10000, 100000000) or row.get('status') != 'consistent':
        return False
    for amount, exact in ((sales.now, statement.now), (sales.before, statement.before)):
        if (exact / unit).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP) * unit != amount:
            return False
    return True


def metrics(report, year, facts):
    sales = facts.get('revenue')
    if not sales or sales.now <= 0 or sales.growth is None:
        return None
    rows = [row for row in report['diagnosis']['facts'] if row['id'] == 'revenue']
    if len(rows) != 1:
        return None
    statement, cost = facts.get('statement_revenue'), facts.get('cost')
    result = {'growth': round(float(sales.growth), 2), 'pages': _pages(sales)}
    if rows[0].get('baseline') == '调整后':
        result['adjusted'] = True
    if statement and statement.before is not None and (sales.now, sales.before) != (statement.now, statement.before):
        if not _matches_precision(rows[0], sales, statement):
            return None
        result.update(rounded=True, pages=_pages(sales, statement))
    elif statement and statement.before is not None and cost and cost.before is not None and min(cost.now, cost.before) >= 0:
        now, before = 1 - cost.now/sales.now, 1 - cost.before/sales.before
        result.update(margin=round(float(now*100), 2), margin_delta=round(float((now-before)*100), 2),
                      pages=_pages(sales, statement, cost))
    direct = direct_cash(report, facts, year)
    if direct and 'capex' in direct[0]:
        spend, old = direct[0]['capex']
        refs = direct[1]
    else:
        capex = _annual_capex(report, facts.get('cashflow'))
        if not capex:
            return result
        spend, old, refs = capex.now, capex.before, capex.sources
    if old is not None and old > 0 and spend >= 0:
        result.update(spending=round(float((spend/old-1)*100), 2),
                      pages=sorted(set(result['pages']) | {ref['page'] for ref in refs}))
    return result


def candidate(catalog, code, year):
    rows = [row for row in catalog.company_filings(code, year)
            if row['kind'] == 'annual' and row['year'] == year and row['code'] == code]
    if len(rows) != 1:
        return None
    row = rows[0]
    match = PDF_PATH.fullmatch(row['url'].removeprefix(PDF_BASE))
    title = ANNUAL.search(row['title'])
    if (not row['url'].startswith(PDF_BASE) or not match or match[2] != row['id'] or match[1] != row['date']
            or not title or int(title[1]) != year or row['disclosed_code'] != code):
        return None
    try:
        published = date.fromisoformat(row['date'])
    except ValueError:
        return None
    if date(year, 12, 31) < published <= datetime.now(CHINA).date():
        return row


def public_snapshot(report, row, pattern):
    if not report.get('id') or identity(report | {'disclosure': None}) != (row['code'], row['year'], 'annual'):
        return None
    page = _business_page(report, pattern)
    data = metrics(report, row['year'], _facts(report, row['year'])) if page else None
    if data:
        return data | {'business_page': page, 'code': row['code'], 'year': row['year']}


def counterfactuals(current, peer, facts, name):
    sales = facts['revenue']
    benchmark = sales.before * (1 + Decimal(str(peer['growth'])) / 100)
    if benchmark <= 0:
        return {}
    gap = sales.now - benchmark
    company = peer['name']
    driver = '高速模块出货量、代际切换和单价' if name == '光通信' else '磷肥销量、吨价和出口结构'
    tests = {'彼得·林奇': f'上年收入为 {money(sales.before)}。若按同业中增速最高的{company}（{peer["growth"]:+.2f}%）增长，'
             f'本期收入约 {money(benchmark)}，实际为 {money(sales.now)}，差额约 {money(gap)}。先拆{driver}，再判断差额来自哪里。'}
    if 'margin_delta' in current and 'margin_delta' in peer:
        old = 1 - facts['cost'].before / sales.before
        rate = old + Decimal(str(peer['margin_delta'])) / 100
        if 0 <= rate <= 1:
            delta = sales.now * rate - (sales.now - facts['cost'].now)
            tests['段永平'] = (f'保持本期收入不变，把本公司毛利率的变化（{current["margin_delta"]:+.2f} 个百分点）换成{company}的'
                              f' {peer["margin_delta"]:+.2f} 个百分点，毛利率将约为 {rate*100:.2f}%，毛利相对实际变化约 {money(delta)}。'
                              '比较的是改善幅度，不是直接套用对方的毛利率。')
    stock = facts.get('inventory')
    if stock and stock.growth is not None and stock.now > 0 and not current.get('rounded'):
        required = sales.before * stock.now / stock.before
        actual = '高于' if sales.now > required else '低于' if sales.now < required else '等于'
        scenario = '高于' if benchmark > required else '低于' if benchmark < required else '等于'
        tests['查理·芒格'] = (f'反过来，固定期末存货 {money(stock.now)}。要让存货占全年收入的比例不超过上年，收入至少要达到 {money(required)}'
                              f'（同比 {stock.growth:+.2f}%）。实际收入{actual}门槛，按{company}增速重算的收入{scenario}门槛。'
                              '这是对增长依赖度的检验，不是周转率或滞销结论。')
        current['pages'] = sorted(set(current['pages'] + _pages(stock)))
    return tests


def comparison(current, rows, facts, name):
    peers = [row for row in rows if row['role'] == '同业' and row['status'] == 'ready']
    if len(peers) < 2:
        if any(row['role'] == '同业' and row['status'] == 'pending' for row in rows):
            return '如果只按同业的速度增长，这家公司能做到多少收入？', '', {}
        return '同年可核验的同业不足两家，暂不判断增长是否领先。', '', {}
    low, high = min(row['growth'] for row in peers), max(row['growth'] for row in peers)
    growth = current['growth']
    if growth > high:
        lead = f'本公司收入增速高于样本上沿 {growth-high:.2f} 个百分点'
    elif growth < low:
        lead = f'本公司收入增速低于样本下沿 {low-growth:.2f} 个百分点'
    else:
        lead = '本公司收入增速落在样本区间内'
    common = '样本收入也都在增长，不能把全部增量归为公司抢占份额。' if low > 0 and growth > 0 else '收入增速差不能直接当作市场份额变化。'
    detail = f'同业收入增速区间为 {low:+.2f}% 至 {high:+.2f}%。{common}'
    margins = [row['margin_delta'] for row in peers if 'margin_delta' in row]
    if len(margins) >= 2 and 'margin_delta' in current:
        change = current['margin_delta']
        if change > max(margins):
            detail += f'毛利率变化比样本最高值多 {change-max(margins):.2f} 个百分点，仍要排除产品组合和采购成本影响。'
        elif change < min(margins):
            detail += f'毛利率变化比样本最低值少 {min(margins)-change:.2f} 个百分点，先查价格、成本和产品结构。'
        else:
            lead += '，但毛利率变化仍在样本区间内' if growth > high else '，毛利率变化在样本区间内'
            detail += f'公司毛利率变动 {change:+.2f} 个百分点，同业为 {min(margins):+.2f} 至 {max(margins):+.2f} 个百分点，不能据此确认定价权。'
    fastest = max(peers, key=lambda row: row['growth'])
    tests = counterfactuals(current, fastest, facts, name)
    if 'margin_delta' in current:
        sales, costs = facts['revenue'], facts['cost']
        scale = (sales.now - sales.before) * (1 - costs.before / sales.before)
        gross = sales.now - costs.now - (sales.before - costs.before)
        detail += (f'本公司毛利同比变化 {money(gross)}。按上年毛利率算，收入变化贡献 {money(scale)}，'
                   f'余下 {money(gross-scale)} 来自毛利率变化。')
    return lead, detail, tests


def build(report, catalog, load=None):
    matched = subject(report)
    if not matched:
        return None
    name, code, year, page = matched
    facts = _facts(report, year)
    current = metrics(report, year, facts)
    if not current:
        return None
    current['business_page'] = page
    rows = []
    for role, member, label, pattern in CHAINS[name][1]:
        if member == code:
            continue
        item = dict(role=role, code=member, label=label, status='missing')
        rows.append(item)
        row = candidate(catalog, member, year)
        if not row:
            continue
        item.update(name=row['name'], date=row['date'], url=row['url'], status='pending')
        data = catalog.chain_snapshot(row['id'], VERSION)
        if data and (data.get('code'), data.get('year')) != (member, year):
            data = None
        if not data and load:
            data = load(row, pattern)
            if data and (data.get('code'), data.get('year')) == (member, year):
                catalog.save_chain_snapshot(row['id'], VERSION, data)
            else:
                item['status'] = 'unavailable'
        if data and (data.get('code'), data.get('year')) == (member, year):
            item.update(data, status='ready')
    lead, detail, tests = comparison(current, rows, facts, name)
    ready = [row for row in rows if row['status'] == 'ready']
    context = ''
    for row in ready:
        if row['role'] == '上游':
            context += f'上游样本{row["name"]}收入同比 {row["growth"]:+.2f}%，不能替代原料报价或交期。'
        elif row['role'] == '下游':
            context += f'下游样本{row["name"]}收入同比 {row["growth"]:+.2f}%，不能替代终端需求或本公司订单。'
    spenders = [row for row in ready if row['role'] == '同业' and 'spending' in row]
    if len(spenders) >= 2:
        ahead = sum(row['spending'] > max(0, row['growth']) for row in spenders)
        context += f'{len(spenders)} 家有购建对照的同业中，{ahead} 家购建支出增长且快于收入。购建不等于新增产能。'
    watch = ('下期对照高速模块出货量和单位毛利。若收入仍领先，但单位毛利下滑、库存快于销量，优先排查降价换量或提前备货。'
             if name == '光通信' else '下期对照磷肥吨价、吨成本和库存量。若吨价回落而矿石、硫磺成本未同步下降，先检验价差收窄对毛利的影响。')
    return dict(name=name, year=year, current=current, rows=rows, ready=len(ready), lead=lead, detail=detail,
                tests=tests, context=context, watch=watch,
                notice='按同一财年事后对照，非报告发布当日可得信息。样本为公司整体口径，不是行业均值，也不表示双方存在供销关系。')
