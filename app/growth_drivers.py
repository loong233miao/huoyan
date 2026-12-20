"""Separate disclosed growth contributions from volume-based sensitivities."""

import re
from decimal import Decimal

from app.core import UNITS
from app.narrative import money
from app.periodic import PERIOD_AMOUNT, dec, product_signals, text_evidence


_HEADER = re.compile(r'营业收入构成(?:营业收入整体情况)?单位[:：](亿元|万元|元)(?:币种[:：]人民币)?'
                     r'(20\d{2})年(20\d{2})年同比增减金额占营业收入比重金额占营业收入比重$')
_LINE = re.compile(rf'([^\s]+)\s+({PERIOD_AMOUNT})\s+({PERIOD_AMOUNT})[%％]\s+'
                   rf'({PERIOD_AMOUNT})\s+({PERIOD_AMOUNT})[%％]\s+({PERIOD_AMOUNT})[%％]')
_REGIONS = ({'境内', '境外'}, {'国内', '国外'}, {'国内销售', '国外销售'}, {'境内销售', '境外销售'})


def _card(key, title, detail, limit, sources, **extra):
    refs = {(item['report_id'], item['page']): {field: item[field] for field in ('report_id', 'page', 'evidence_id')}
            for item in sources}
    return dict(id=key, title=title, detail=detail, limit=limit, sources=list(refs.values()), **extra)


def _regional_rows(report, year, revenue):
    for page in text_evidence(report):
        if not page.get('id') or not isinstance(page.get('page'), int) or page['page'] <= 0:
            continue
        text = page.get('text', '')
        if '营业收入合计' not in text:
            continue
        lines = [line.strip() for line in text.splitlines() if line.strip()]
        for index, line in enumerate(lines):
            if not line.startswith('营业收入合计'):
                continue
            header = _HEADER.search(''.join(''.join(lines[max(0, index-12):index]).split()))
            if not header or (int(header[2]), int(header[3])) != (year, year-1):
                continue
            tail = lines[index+1:index+85]
            if any(row.startswith('营业收入合计') for row in tail):
                continue
            if '分地区' not in tail:
                continue
            start = tail.index('分地区')
            if start + 3 >= len(tail) or tail[start+3] != '分销售模式' or '分销售模式' in tail[:start]:
                continue
            rows = {}
            for raw in (line, *tail[start+1:start+3]):
                match = _LINE.fullmatch(raw)
                if not match:
                    break
                amount, share, old, old_share, rate = map(dec, match.groups()[1:])
                amount, old = amount * UNITS[header[1]], old * UNITS[header[1]]
                if amount < 0 or old <= 0 or any(abs(actual - printed) > Decimal('.06') for actual, printed in (
                        (amount / revenue.now * 100, share), (old / revenue.before * 100, old_share),
                        ((amount / old - 1) * 100, rate))):
                    break
                rows[match[1]] = (amount, old)
            else:
                if rows.pop('营业收入合计', None) != (revenue.now, revenue.before) or set(rows) not in _REGIONS:
                    continue
                if tuple(map(sum, zip(*rows.values()))) != (revenue.now, revenue.before):
                    continue
                yield rows, dict(report_id=report['id'], evidence_id=page['id'], page=page['page'])


def _regional(report, year, revenue):
    tables = list(_regional_rows(report, year, revenue))
    if len(tables) != 1:
        return None
    rows, ref = tables[0]
    total = revenue.now - revenue.before
    name, other = sorted(rows, key=lambda key: abs(rows[key][0] - rows[key][1]), reverse=True)
    amount, old = rows[name]
    change = amount - old
    if not change:
        return None
    residual = total - change
    title = f'{name}增长抵消了{other}下滑' if change > 0 > residual else (
        f'{other}增长没能抵消{name}下滑' if change < 0 < residual else f'{name}是收入变动较大的一端')
    if total == 0:
        title = '两地收入变动互相抵消'
    detail = (f'{name}收入从 {money(old)} 变为 {money(amount)}，变化 {money(change)}；{other}变化 {money(residual)}。'
              f'两项相加，公司收入变化 {money(total)}。{name}占比从 {old/revenue.before*100:.2f}% 变为 {amount/revenue.now*100:.2f}%。')
    flat = revenue.now - change
    test = (f'如果{name}收入停留在上年、{other}维持本期，公司收入将为 {money(flat)}，同比 {(flat/revenue.before-1)*100:+.2f}%。')
    if 0 < total <= amount and change > 0:
        test += f'固定{other}收入，{name}较本期下降 {total/amount*100:.2f}% 就会抹去全部收入增量。'
    return _card('region_test', title, detail + test, '地区按年报分类，不等于终端客户所在地；还要排除汇率、销售渠道和交付节奏的影响。',
                 [ref, *revenue.sources])


def _physical(item, facts, earlier):
    sold, made, left = item.current
    old_sold, _, old_left = item.previous
    if sold <= 0:
        return None
    unit = item.unit
    spread = made - sold
    delta = left - old_left
    reconciled = spread == delta
    title = f'{item.name}：产销差与库存变化' + ('对得上' if reconciled else '不一致')
    detail = (f'销量 {old_sold:,f} → {sold:,f} {unit}（{item.sales:+.2f}%），产量 {made:,f} {unit}（{item.output:+.2f}%）。'
              f'产量减销量为 {spread:,f} {unit}，库存 {old_left:,f} → {left:,f} {unit}，变化 {delta:,f} {unit}。')
    sources = [item.source]
    if item.stock_conflict:
        title = f'{item.name}：产销差对得上，库存同比待核'
        detail += f'库存同比披露 {item.stock:+.2f}%，按表内数量复算 {delta/old_left*100:+.2f}%，两者不符。先核对原始精度和统计口径，不用该同比判定去库。'
    elif not reconciled:
        detail += f'库存变动减产销差还有 {delta-spread:,f} {unit} 未解释，先核对外购、内部领用或报废。'
    ratio, previous_ratio = left / sold, old_left / old_sold
    prior = next((row for row in earlier if row.previous and row.name == item.name and row.unit == unit
                  and row.current == item.previous), None)
    if prior:
        initial = prior.previous[2] / prior.previous[0]
        detail += f'近三年期末库存占当年销量的比例依次为 {initial*100:.2f}%、{previous_ratio*100:.2f}%、{ratio*100:.2f}%。'
        if initial < ratio < previous_ratio:
            detail += '相对销量，库存压力比上年小，但还没回到两年前的水平。'
        elif initial < previous_ratio < ratio:
            detail += '连续两年上升，要核对备货能否转成销售和回款。'
        sources.append(prior.source)
    else:
        detail += f'期末库存占全年销量的比例为 {ratio*100:.2f}%，上年为 {previous_ratio*100:.2f}%。'
    stock = facts.get('inventory')
    if stock and stock.growth is not None and stock.now >= 0:
        detail += f'合并存货账面金额同比 {stock.growth:+.2f}%，可能还含原料和在产品，不能当成这类产品的库存量。'
        sources.extend(stock.sources)
    limit = '公司出货不等于终端销售。若下期库存占销量比回升、回款同时转弱，再查备货是否过量。'
    return _card('physical_test', title, detail, limit, sources, conflict=item.stock_conflict or not reconciled)


def breakdown(item, sales, old_sales, cost, old_cost, sources, industry=None):
    sold, old_sold = item.current[0], item.previous[0]
    price, old_price = sales / sold, old_sales / old_sold
    expense, old_expense = cost / sold, old_cost / old_sold
    volume = (sold - old_sold) * (old_price - old_expense)
    mix = sold * (price - old_price)
    saving = sold * (old_expense - expense)
    gross = sales - cost
    delta = gross - (old_sales - old_cost)
    unit = item.unit
    prefix = next((key for key in ('亿', '万', '千', '百') if unit.startswith(key) and unit != '千克'), '')
    factor = {'亿': 100000000, '万': 10000, '千': 1000, '百': 100, '': 1}[prefix]
    label = unit[len(prefix):]
    scope = (f'假设“{industry}”全部收入和成本都对应“{item.name}”的销量。两表口径未证实一致，以下只是情景，不是产品实售价。'
             if industry else f'按同名产品“{item.name}”测算，上年金额由披露增幅倒推，有舍入误差。')
    detail = (f'{scope}平均收入约 {old_price/factor:,.2f} → {price/factor:,.2f} 元/{label}，'
              f'平均成本约 {old_expense/factor:,.2f} → {expense/factor:,.2f} 元/{label}。'
              f'毛利变化 {money(delta)}：销量贡献 {money(volume)}，均价与结构贡献 {money(mix)}，单位成本贡献 {money(saving)}。')
    test = ''
    scenario = None
    if gross > 0:
        remaining = sales * Decimal('.95') - cost
        if remaining > 0:
            required = sold * gross / remaining
            test = (f'若单位收入下降 5%、单位成本不变，销量需增加 {(gross/remaining-1)*100:.2f}%'
                    f' 至约 {required:,.2f} {unit} 才能保住本期毛利额。')
            if required > item.current[1]:
                test += f'比本期产量多 {required-item.current[1]:,.2f} {unit}，需核对可售库存和新增交付能力，不能把本期产量当作产能上限。'
        else:
            test = '若平均收入下降 5%、单位成本不变，单位毛利将不再为正，多卖也保不住本期毛利额。'
        scenario = dict(sales=str(sales), cost=str(cost), sold=str(sold), made=str(item.current[1]), unit=unit)
    title = ('假设口径一致，' if industry else f'{item.name}：') + '毛利变化来自量、价还是成本？'
    return _card('unit_test', title, detail + test, '产品升级、渠道或地区结构也会改变均价，不能认定同款涨价。此拆法与收入规模、毛利率拆解不可相加。',
                 sources, scenario=scenario, proxy=bool(industry), product=item.name)


def _industry(report, facts, physical):
    if len(physical) != 1 or not physical[0].previous or physical[0].current[0] <= 0:
        return None
    item = physical[0]
    if not item.name.endswith(('行业', '制造业')):
        return None
    revenue, statement, cost = facts['revenue'], facts.get('statement_revenue'), facts.get('cost')
    if not statement or not cost or cost.before is None or min(cost.now, cost.before) <= 0:
        return None
    if (statement.now, statement.before) != (revenue.now, revenue.before):
        return None
    rows = product_signals(report, include_gains=True, limit=None, industries=True)
    if len(rows) != 1:
        return None
    row = rows[0]
    def sector_name(name):
        return re.sub(r'(?:设备)?(?:制造业|行业)$', '', name.replace(' ', ''))
    if not sector_name(row['name']) or sector_name(row['name']) != sector_name(item.name):
        return None
    if not row.get('evidence_id') or not isinstance(row.get('page'), int) or row['page'] <= 0:
        return None
    if sum(len(re.findall(r'(?m)^[ \t]*销售量[ \t]+\S+', page.get('text', ''))) for page in text_evidence(report)) != 1:
        return None
    if (dec(row['revenue']), dec(row['cost'])) != (revenue.now, cost.now):
        return None
    for field, expected in [('growth', revenue.growth), ('cost_growth', cost.growth)]:
        printed = dec(row.get(field))
        if printed is None or abs(printed - expected) > Decimal('.06'):
            return None
    refs = [item.source, row, *revenue.sources, *statement.sources, *cost.sources]
    return breakdown(item, revenue.now, revenue.before, cost.now, cost.before, refs, row['name'])


def analyze(report, year, facts, physical, earlier, unit_margin):
    revenue = facts['revenue']
    if revenue.now <= 0 or revenue.before <= 0:
        return []
    region = _regional(report, year, revenue)
    unit = unit_margin.pop('breakdown') if unit_margin else _industry(report, facts, physical)
    candidates = [item for item in physical if item.previous and item.current[0] > 0]
    selected = next((item for item in candidates if item.stock_conflict), None)
    if not selected and unit:
        selected = next((item for item in candidates if item.name == unit['product']), None)
    selected = selected or next(iter(candidates), None)
    scope = _physical(selected, facts, earlier) if selected and (not selected.stock_conflict or unit or region) else None
    return [card for card in (region, scope, unit) if card]
