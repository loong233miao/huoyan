"""Local operating-cycle hypotheses. Only cited filings supply company facts."""

import re
from dataclasses import dataclass
from decimal import Decimal

from app import capital_review, filing_review, financial_checks, growth_drivers, master_views, operating_lenses, profit_outlook, research_thesis
from app.core import UNITS
from app.filing_verification import identity
from app.narrative import money
from app.periodic import CAPEX_LABEL, dec, text_evidence


@dataclass(frozen=True)
class Pair:
    now: Decimal
    before: Decimal | None
    sources: list

    @property
    def growth(self):
        if self.before is not None and self.before > 0:
            return (self.now / self.before - 1) * 100


def _ref(report, evidence):
    return {'report_id': report['id'], 'page': evidence.get('page'),
            'evidence_id': evidence.get('evidence_id') or evidence.get('id')}


def _pages(report):
    return {(page.get('id'), page.get('page')) for page in text_evidence(report)}


def _valid(report, sources, pages):
    return bool(sources) and all(source.get('report_id') == report['id'] and source.get('evidence_id')
                                 and isinstance(source.get('page'), int) and source['page'] > 0
                                 and (source['evidence_id'], source['page']) in pages for source in sources)


def _facts(report, year):
    view = report.get('interim_view')
    pages = _pages(report)
    facts = {}
    if view:
        rows = list(view.get('cumulative', []))
        raw = report['interim'].get('cumulative', {})
        if raw.get('cost') and raw.get('revenue'):
            rows.append(raw['cost'] | {'key': 'cost', 'unit': '元'})
            rows.append(raw['revenue'] | {'key': 'statement_revenue', 'unit': '元'})
        for row in rows:
            sources = row.get('sources', [])
            value = dec(row.get('value'))
            if value is None or not _valid(report, sources, pages) or row.get('unit') not in ('元', '%'):
                continue
            if (row['key'] == 'gross_margin') != (row['unit'] == '%'):
                continue
            facts[row['key']] = Pair(value, None if row.get('yoy_na') else dec(row.get('previous')), sources)
        return facts
    for row in (report.get('diagnosis') or {}).get('facts', []):
        sources = [_ref(report, row)]
        unit = UNITS.get(row.get('unit'))
        now, before = dec(row.get('current')), dec(row.get('previous'))
        if not unit or now is None or not _valid(report, sources, pages) or row.get('disclosed_not_applicable'):
            continue
        if row.get('status') not in ('consistent', 'extracted', 'calculated'):
            continue
        if row.get('period') != f'{year}年度' or row.get('previous_period') != f'{year - 1}年度':
            continue
        facts[row['id']] = Pair(now * unit, before * unit if before is not None else None, sources)
    return facts


def evidence_ledger(report, public=None):
    code, year, kind = identity(report)
    if not year or not code or not kind or report.get('synthetic'):
        return []
    interim = report.get('interim_view')
    if interim and (interim.get('year'), interim.get('quarter')) != (year, report['interim'].get('quarter')):
        return []
    facts = _facts(report, year)
    balanced = not interim and operating_lenses.verified_bridge(report, facts) is not None
    official = bool((report.get('disclosure') or {}).get('id'))
    calculated = {row['id'] for row in (report.get('diagnosis') or {}).get('facts', []) if row.get('status') == 'calculated'}
    risky = bool(interim and interim.get('risky'))
    result = []
    for key, field, label in [('revenue', 'revenue', '营业收入'), ('profit', 'profit', '归母净利'),
                              ('deducted_profit', 'core', '扣非归母'), ('cashflow', 'cash', '经营现金净额')]:
        fact = facts.get(key)
        value = fact.now if fact else None
        external = Decimal(str(public[field])) if public and public[field] is not None else None
        conflict = value is not None and external is not None and abs(value - external) >= 1
        if risky:
            grade, reason = '?', '本期存在口径变化，暂停跨期推断'
        elif conflict:
            grade = '?'
            reason = '先核对营业收入与营业总收入范围' if key == 'revenue' else '核对重述、原文单位及识别结果'
        elif not fact:
            grade, reason = ('C', '仅有第三方数据') if external is not None else ('?', '没有可定位金额')
        elif key in calculated:
            grade, reason = 'D', '由报表数据计算，不是直接披露值'
        elif key == 'cashflow' and balanced and official and public and public.get('same_document'):
            grade, reason = 'A', '官方原件定位，两期利润与经营现金调节表勾稽通过'
        else:
            grade, reason = 'B', '原文已定位，未完成独立勾稽'
        result.append(dict(key=key, label=label, grade=grade, reason=reason, conflict=conflict,
                           local=str(value) if value is not None else None,
                           external=str(external) if external is not None else None,
                           sources=fact.sources if fact else []))
    return result


_NUM = r'[-+−]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?'
_FLOW = re.compile(rf'^经营活动产生的现金流量净额\s+({_NUM})\s+({_NUM})$', re.M)
_PAYMENT = re.compile(rf'^{CAPEX_LABEL}\s+({_NUM})\s+({_NUM})$', re.M)


def _annual_capex(report, cash):
    if not cash or cash.before is None or cash.now == cash.before == 0:
        return None
    matches = []
    parent = False
    for page in text_evidence(report):
        text = '\n'.join(line.strip() for line in page.get('text', '').splitlines() if line.strip())
        for label in ('经营活动产生的现金流量净额', CAPEX_LABEL):
            text = re.sub(r'\s*'.join(label), label, text)
        if '现金流量表' in text:
            parent = text.rfind('母公司现金流量表') > text.rfind('合并现金流量表')
        if parent or CAPEX_LABEL not in text:
            continue
        flows, payments = list(_FLOW.finditer(text)), list(_PAYMENT.finditer(text))
        if len(flows) != 1 or len(payments) != 1:
            continue
        flow, payment = flows[0], payments[0]
        if '投资活动产生的现金流量' not in text[flow.end():payment.start()]:
            continue
        units = {unit for unit in UNITS.values() if dec(flow[1]) * unit == cash.now and dec(flow[2]) * unit == cash.before}
        if len(units) != 1 or min(dec(payment[1]), dec(payment[2])) < 0:
            continue
        unit = units.pop()
        matches.append(Pair(dec(payment[1]) * unit, dec(payment[2]) * unit, [_ref(report, page)]))
    if len(matches) == 1 and _valid(report, matches[0].sources, _pages(report)):
        return matches[0]


_VOLUME = re.compile(rf'^(销售量|生产量|库存量)\s+(\S{{1,10}})\s+({_NUM})\s+({_NUM})\s+({_NUM})[%％]$')
_PRODUCT = re.compile(r'[\u4e00-\u9fffA-Za-z][\u4e00-\u9fffA-Za-z0-9、/（）()·\- ]{0,27}')
_PHYSICAL = re.compile(r'(?:亿|万|千|百)?(?:吨|件|只|台|个|套|辆|块|千克|公斤|克|米|平方米|立方米|片|支|瓶|箱|双|条|升|台/套|只、套|只/件|kg|t)')
_HEADER = '主要产品单位生产量销售量库存量生产量比上年增减（%）销售量比上年增减（%）库存量比上年增减（%）'


@dataclass(frozen=True)
class Volume:
    name: str
    unit: str
    sales: Decimal
    output: Decimal
    stock: Decimal
    current: tuple
    previous: tuple | None
    source: dict
    stock_conflict: bool = False


def _vertical(lines, year, source):
    for start, header in enumerate(lines):
        if not header.replace(' ', '').endswith(f'项目单位{year}年{year - 1}年同比增减'):
            continue
        index = start + 1
        while index + 3 < len(lines):
            name = lines[index]
            index += 1
            if name.endswith('/') and index + 3 < len(lines):
                name += lines[index]
                index += 1
            parts = [_VOLUME.fullmatch(line) for line in lines[index:index + 3]]
            if not all(parts) or [part[1] for part in parts] != ['销售量', '生产量', '库存量']:
                break
            index += 3
            if len({part[2] for part in parts}) != 1:
                continue
            numbers = [tuple(map(dec, part.groups()[2:])) for part in parts]
            if any(now < 0 or prev <= 0 for now, prev, rate in numbers):
                continue
            errors = [abs((now / prev - 1) * 100 - rate) > Decimal('.06') for now, prev, rate in numbers]
            current, previous, rates = zip(*numbers)
            if any(errors[:2]) or (errors[2] and current[1] - current[0] != current[2] - previous[2]):
                continue
            yield Volume(name, parts[0][2], *rates, current, previous, source, errors[2])


def _horizontal(lines, source):
    for start, line in enumerate(lines):
        if not line.endswith('产销量情况分析表'):
            continue
        header = ''
        for index in range(start + 1, min(len(lines), start + 18)):
            header += lines[index].replace(' ', '').replace('％', '%')
            if header.endswith(_HEADER):
                break
        else:
            continue
        for row in lines[index + 1:]:
            cells = row.rsplit(None, 7)
            if len(cells) != 8 or not all(re.fullmatch(_NUM, cell) for cell in cells[2:]):
                break
            output, sales, stock, output_rate, sales_rate, stock_rate = map(dec, cells[2:])
            if min(sales, output, stock) < 0 or min(output_rate, sales_rate, stock_rate) < -100:
                continue
            yield Volume(cells[0], cells[1], sales_rate, output_rate, stock_rate, (sales, output, stock), None, source)


def _volumes(report, year, *, include_conflicts=False):
    rows = {}
    pages = _pages(report)
    for page in text_evidence(report):
        text = page.get('text', '')
        if '销售量' not in text or '库存量' not in text:
            continue
        lines = [line.strip() for line in text.splitlines() if line.strip()]
        source = _ref(report, page)
        if not _valid(report, [source], pages):
            continue
        for item in (*_vertical(lines, year, source), *_horizontal(lines, source)):
            if not _PRODUCT.fullmatch(item.name) or item.name.endswith(('其他', '合计', '总计', '小计')):
                continue
            if _PHYSICAL.fullmatch(item.unit):
                rows.setdefault(item.name, []).append(item)
    return [group[0] for group in rows.values() if len(group) == 1 and (include_conflicts or not group[0].stock_conflict)]


def _question(key, title, detail, limit, sources):
    unique = {(source['report_id'], source['page']): {field: source[field] for field in ('report_id', 'page', 'evidence_id')}
              for source in sources}
    return {'id': key, 'title': title, 'detail': detail, 'limit': limit, 'sources': list(unique.values())}


def _volume_signal(volumes, earlier, sector, facts):
    item = volumes[0]
    name, sales, output, stock = item.name, item.sales, item.output, item.stock
    sources = [item.source]
    lead = f'{name}销量同比 {sales:+.2f}%，产量 {output:+.2f}%，库存量 {stock:+.2f}%。'
    extra = ''
    sold, made, left = item.current
    if item.previous:
        old_sold, _, old_left = item.previous
        if made > sold and made - sold == left - old_left:
            lead += f'产量比销量多 {made - sold:,f} {item.unit}，正好等于库存增量。'
        if sold > 0:
            extra = f'期末库存相当于全年销量的 {left / sold * 100:.1f}%，上年为 {old_left / old_sold * 100:.1f}%。'
        for prior in earlier:
            if (prior.name, prior.unit) != (name, item.unit) or (prior.current[0], prior.current[2]) != (old_sold, old_left):
                continue
            if prior.stock > max(prior.sales, 0):
                if sales > 0 and stock < 0:
                    lead += '上年库存快于销量增长，本年已出现消化迹象。'
                elif stock > max(sales, 0):
                    lead += '库存增速连续两年高于销量增速。'
                extra += f'上年销量同比 {prior.sales:+.2f}%，库存同比 {prior.stock:+.2f}%。'
                sources.append(prior.source)
    if sales > 0 and stock < 0:
        title, watch = '销量增长，同时去库', f'下期{name}能否延续销售增长？若补库快于销售且回款转弱，去库可能只是交付时点变化。'
    elif stock > 0 and stock > sales:
        title = '销量在涨，库存涨得更快' if sales > 0 else '销售未增，库存却在增加'
        watch = f'下期{name}销量能否消化新增库存？若库存增速仍高于销量且回款放慢，就要重新审视备货理由。'
        cash = facts.get('cashflow')
        if cash and cash.before is not None:
            if cash.now < cash.before or cash.now < 0:
                watch = '现金也承压，暂不能只按主动备货解释。若下期销量跟上、库存回落且回款改善，再减轻担忧。'
            elif sales > 0 and cash.now > max(0, cash.before):
                watch = '公司现金流改善，单凭库存增长还不能认定滞销。若下期库存仍跑赢销量、回款却转弱，就要重新审视备货理由。'
            sources.extend(cash.sources)
    elif sales < 0 and stock < 0:
        title, watch = '销量和库存双降，先看是否缩产', f'下期{name}销量和订单能否恢复？若持续缩产，去库不能证明需求回暖。'
    elif sales < 0:
        title, watch = '销量收缩，利润能否守住？', f'若{name}销量继续下降，售价和单位成本的差额能否弥补销量损失？'
    else:
        title, watch = '产量变了，销量跟上了吗？', f'下期{name}的产销差是否扩大？若库存与应收同时加速，先查终端消化。'
    if sector == '酒类':
        title, watch = '酒厂库存与渠道库存要分开看', _CHECKS[sector]
    if len(volumes) > 1:
        opposite = next((other for other in volumes[1:] if other.sales * sales < 0), None)
        other = opposite or volumes[1]
        if opposite:
            title = '不同产品的销量走势分化'
            watch = '下期哪个品类贡献了更多毛利？先核对收入权重和单位毛利，不能用单一品类代表公司。'
        lead += f'{other.name}销量同比 {other.sales:+.2f}%。'
        sources.append(other.source)
    limit = '公司实物库存不代表行业库存或终端动销。' + watch
    return title, lead, watch, _question('volume', '卖出去的货，跟上了生产节奏吗？', lead + extra, limit, sources)


def _history(report, prior_reports, revenue):
    code, year, kind = identity(report)
    if kind != 'annual' or not re.fullmatch(r'\d{6}', code):
        return None
    matches = [item for item in prior_reports if identity(item) == (code, year - 1, 'annual')]
    if len(matches) != 1:
        return None
    previous = _facts(matches[0], year - 1)
    prior = previous.get('revenue')
    if not prior or prior.now != revenue.before or prior.growth is None:
        return None
    return previous, matches[0]


def _unit_margin(report, volumes, products, revenue):
    by_name = {item.name.replace(' ', ''): item for item in volumes if item.previous}
    for row in products:
        item = by_name.get(row['name'])
        if not item or item.current[0] <= 0 or not _valid(report, [row], _pages(report)):
            continue
        values = [dec(row.get(key)) for key in ('revenue', 'cost', 'growth', 'cost_growth', 'margin', 'delta')]
        if None in values:
            continue
        sales, cost, growth, cost_growth, margin, delta = values
        if sales <= 0 or sales > revenue.now or cost <= 0 or min(growth, cost_growth) <= -100:
            continue
        old_sales, old_cost = sales / (1 + growth / 100), cost / (1 + cost_growth / 100)
        if old_sales > revenue.before * Decimal('1.0005') or abs((1 - old_cost / old_sales) * 100 - margin + delta) > Decimal('.06'):
            continue
        if abs((1 - cost / sales) * 100 - margin) > Decimal('.06'):
            continue
        sold, previous = item.current[0], item.previous[0]
        price_change = (sales / sold / (old_sales / previous) - 1) * 100
        cost_change = (cost / sold / (old_cost / previous) - 1) * 100
        unit_change = (sales - cost) / sold - (old_sales - old_cost) / previous
        def direction(change):
            return ('上升' if change > 0 else '下降') + f' {abs(change):.2f}%' if change else '持平'
        detail = (f'{item.name}销量同比 {item.sales:+.2f}%，用同名产品收入和成本分别除以销量，平均售价约{direction(price_change)}，'
                  f'单位成本约{direction(cost_change)}。每{item.unit}的单位毛利约变化 {money(unit_change)}。')
        limit = '上期收入和成本按披露增幅反推，含舍入误差。规格和客户结构变化也会改变均价，不能单凭均价判断涨价或降本。'
        question = _question('unit_margin', f'{item.name}每卖一{item.unit}，赚得更多了吗？', detail, limit, [item.source, row])
        question['comparison'] = (item.name, item.sales, price_change, cost_change, unit_change)
        question['breakdown'] = growth_drivers.breakdown(item, sales, old_sales, cost, old_cost, question['sources'])
        return question


def _recheck(facts, previous):
    keys = ('revenue', 'cashflow', 'deducted_profit', 'receivables', 'inventory')
    if not all(key in facts and key in previous and facts[key].before == previous[key].now for key in keys):
        return None
    cash, profit = facts['cashflow'], facts['deducted_profit']
    if min(cash.now, cash.before, profit.now, profit.before) <= 0 or cash.now <= cash.before:
        return None
    before, now = cash.before / profit.before, cash.now / profit.now
    if before >= 1 or now <= before or facts['revenue'].growth <= 0:
        return None
    for key in ('inventory', 'receivables'):
        if previous[key].growth is None or previous[key].growth <= max(previous['revenue'].growth, 0):
            return None
        if facts[key].growth is None or facts[key].growth >= facts['revenue'].growth:
            return None
    detail = (f'上年应收和存货都比收入增长快。本年收入增长 {facts["revenue"].growth:.2f}%，'
              f'应收账款同比 {facts["receivables"].growth:+.2f}%，存货同比 {facts["inventory"].growth:+.2f}%。'
              + _conversion(facts))
    limit = '只是相对收入的占款压力减轻，不代表上年欠款已收回。还需区分客户付款、供应商账期与预收款的作用。'
    sources = [source for group in (previous, facts) for key in keys for source in group[key].sources]
    return _question('recheck', '上年被应收和存货占用的钱，缓过来了吗？', detail, limit, sources)


def _conversion(facts):
    cash, profit = facts['cashflow'], facts['deducted_profit']
    return f'经营现金与扣非归母利润之比从 {cash.before / profit.before:.2f} 倍回升到 {cash.now / profit.now:.2f} 倍。'


def _economics(facts, interim):
    revenue = facts['revenue']
    if min(revenue.now, revenue.before) <= 0:
        return None
    estimated = interim and 'cost' not in facts
    if estimated:
        gross = facts.get('gross_margin')
        if not gross or gross.before is None:
            return None
        rate, old_rate = gross.now / 100, gross.before / 100
        sources = revenue.sources + gross.sources
    else:
        statement, cost = facts.get('statement_revenue'), facts.get('cost')
        if not statement or not cost or cost.before is None or min(cost.now, cost.before) < 0:
            return None
        if (statement.now, statement.before) != (revenue.now, revenue.before):
            return None
        rate, old_rate = 1 - cost.now / revenue.now, 1 - cost.before / revenue.before
        sources = revenue.sources + statement.sources + cost.sources
    scale = (revenue.now - revenue.before) * old_rate
    efficiency = revenue.now * (rate - old_rate)
    def effect(amount):
        return ('增加' if amount >= 0 else '减少') + money(abs(amount))
    detail = (f'毛利率从 {old_rate*100:.2f}% 变为 {rate*100:.2f}%。按上期毛利率算，收入变化使毛利{effect(scale)}；'
              f'再按本期收入算，毛利率变化使毛利{effect(efficiency)}。两项合计{effect(scale + efficiency)}。')
    if efficiency:
        detail += f'假设本期收入不变、毛利率回到上期水平，毛利将{effect(-efficiency)}。这是敏感性测算，不是预测。'
    if estimated:
        detail += '按已取到的累计毛利率估算，存在舍入差。'
    limit = '收入变化包含销量、售价和产品结构，毛利率变化也可能来自采购时滞。没有单位成本和同行对照，不能认定成本优势。'
    if efficiency > 0:
        limit += '若旧库存耗尽或同行复产后毛利率回落，改善就未必能延续。'
    elif efficiency < 0:
        limit += '若销量回升但毛利率继续下降，先查降价、产品结构与原料挤压。'
    return scale, efficiency, _question('economics', '毛利的变化，靠规模还是靠每元收入赚得更多？', detail, limit, sources)


def _cash(facts, interim):
    cash, capex = facts.get('cashflow'), facts.get('capex')
    if not cash:
        return None
    detail = f'经营现金流净额 {money(cash.now)}。'
    sources = list(cash.sources)
    if cash.before is not None:
        detail += f'上年同期为 {money(cash.before)}。'
    profit = facts.get('deducted_profit') or facts.get('profit')
    if profit and profit.now > 0:
        label = '扣非归母净利润' if facts.get('deducted_profit') else '归母净利润'
        detail += f'经营现金流净额相当于{label}的 {cash.now / profit.now:.2f} 倍。'
        sources.extend(profit.sources)
    if capex and capex.now >= 0:
        detail += f'扣除购建长期资产支付的 {money(capex.now)}，现金余量约 {money(cash.now - capex.now)}。'
        if cash.before is not None and capex.before is not None and capex.before >= 0:
            detail += f'上年同期扣除后的余量为 {money(cash.before - capex.before)}。'
        sources.extend(capex.sources)
    if not interim:
        for key, label in [('receivables', '应收账款'), ('inventory', '存货账面价值')]:
            item = facts.get(key)
            if item and item.growth is not None and item.growth > max(0, facts['revenue'].growth):
                detail += f'期末{label}较上年末增长 {item.growth:.2f}%，快于收入。'
                sources.extend(item.sources)
    limit = '经营现金还受付款时点影响。若应付增加、应收账龄拉长，现金改善也不能直接归因于回款。'
    if capex:
        limit += '购建支出未拆维持与扩张，差额不是可分红金额。'
    return _question('cash_check', '赚到的利润，有多少变成了可用现金？', detail, limit, sources)


def _cash_pressure(facts):
    cash, capex = facts.get('cashflow'), facts.get('capex')
    if not cash:
        return None
    if capex and capex.now >= 0 and cash.now < capex.now:
        before = cash.before - capex.before if cash.before is not None and capex.before is not None and capex.before >= 0 else None
        title = '扣除购建支出，现金余量由正转负' if before is not None and before > 0 else '经营现金不够覆盖购建支出'
        detail = f'经营现金流净额 {money(cash.now)}，扣除购建支出 {money(capex.now)}，余量为 {money(cash.now - capex.now)}。'
        if before is not None:
            detail += f'上年同期余量为 {money(before)}。'
        return title, detail, '下期项目交付后，经营现金能否覆盖投入？若仅靠推迟支出填平缺口，不能算回款改善。'
    if cash.now < 0:
        return '经营现金仍是净流出' if cash.before is not None and cash.before < 0 else '经营现金出现净流出', \
            f'经营现金流净额为 {money(cash.now)}。', '下期应收和存货能否释放现金？若净流出持续，核对短债和可用资金。'
    profit = facts.get('profit')
    if profit and profit.before is not None and profit.now > profit.before and cash.before is not None and cash.now < cash.before:
        return ('归母利润增加，经营现金反而减少',
                f'归母利润增加 {money(profit.now - profit.before)}，经营现金流净额减少 {money(cash.before - cash.now)}。',
                '下期应收能否收回、库存能否消化？若占款延续，不能再只用结算时点解释。')


def _profit_gap(facts):
    profit, recurring = facts.get('profit'), facts.get('deducted_profit')
    if not profit or not recurring or profit.before is None or recurring.before is None:
        return None
    if profit.now <= profit.before or recurring.now > recurring.before:
        return None
    detail = (f'归母净利润由 {money(profit.before)} 增至 {money(profit.now)}，扣非归母却从 {money(recurring.before)} '
              f'变为 {money(recurring.now)}。两者差额比上期扩大 {money((profit.now - profit.before) - (recurring.now - recurring.before))}。')
    watch = '剔除非经常项目后，下期扣非利润能否恢复增长？先查处置、补助等明细，不能把差额全算成某一项。'
    return '归母增长，扣非却没跟上', watch, _question('recurring', '利润增长是主业带来的吗？', detail, watch,
                                                    profit.sources + recurring.sources)


def _sector(report):
    brief = report.get('company_brief') or (report.get('profile') or {}).get('company_brief') or {}
    for key in ('industry', 'business'):
        field = brief.get(key) or {}
        if field.get('report_id', report['id']) != report['id'] or not _valid(report, [_ref(report, field)], _pages(report)):
            continue
        text = str(field.get('value', ''))
        for pattern, driver in [
            ('银行业|商业银行|货币金融服务', '银行'), ('保险业|人寿保险|财产保险', '保险'),
            ('磷肥|化肥|煤化工|硝酸铵|化工原料', '化工'), ('采矿|矿山|煤炭|有色金属|石油开采', '资源'),
            ('光模块|光通信|光电子|通信设备', '光通信'), ('装备|机械|机床', '设备'),
            ('家电|家用电器', '家电'), ('白酒|酿酒|酒类|茅台酒', '酒类'), ('公路|高速通行', '公路'), ('游戏', '游戏')]:
            if re.search(pattern, text):
                return driver, [_ref(report, field)]
    return '', []


_CHECKS = {
    '化工': '对照成品实现价与原料到厂成本。若低价库存用完或同行复产后价差缩小，本期改善就难以延续。',
    '资源': '把权益产量和单位现金成本放在一起看。若商品回落后吨毛利消失，原先更像价格红利。',
    '光通信': '核对高速产品交付、客户验收和回款。若备货增长但订单未转成现金，就要下调对需求的判断。',
    '设备': '先查下游资本预算与新增订单。若收入靠交付旧单、新单却减少，增长可能难以接续。',
    '酒类': '先区分陈酿储备和渠道积货。若批价走低且终端动销变慢，就不能把发货当成需求。',
    '家电': '厂家的货卖给了渠道还是消费者？若终端零售转弱、渠道库存增加，就要下调对出货增长的判断。',
    '公路': '拆分车流量、车型和单车收费。若增量来自新增路段，不能当成原路网需求回升。',
    '游戏': '分开新品上线、老产品留存和递延确认。若流水走弱而收入仍增，复核确认节奏。',
}


def cycle_reading(report, prior_reports=(), *, products=()):
    view = report.get('interim_view')
    if report.get('synthetic') or (view and view.get('risky')) or (report.get('interim') and not view):
        return None
    _, year, kind = identity(report)
    if not year or not kind or not report.get('id'):
        return None
    if view and (view.get('year'), view.get('quarter')) != (year, report['interim'].get('quarter')):
        return None
    facts = _facts(report, year)
    revenue = facts.get('revenue')
    if not revenue or revenue.growth is None or revenue.now < 0:
        return None
    sector, sector_sources = _sector(report)
    scope = {1: '一季度', 2: '半年累计', 3: '前三季度累计'}[view['quarter']] if view else '全年'
    scope = f'{year} 年 · {scope}同比'
    growth = f'营业收入同比 {revenue.growth:+.2f}%。'
    if sector in ('银行', '保险'):
        watch = ('净息差是否企稳？对照逾期和不良生成，区分拨备变化与信用恶化。' if sector == '银行' else
                 '区分承保与投资收益，核对赔付率和新业务价值，不能只看保费。')
        questions = [_question('finance', '还要核实哪些经营数据？', growth, watch, revenue.sources + sector_sources)]
        capital = capital_review.analyze(report, facts, {}, None, sector)
        if capital:
            questions[0] = capital[0] | {'id': 'finance', 'sources': capital[0]['sources'] + sector_sources}
        return dict(scope=scope, title=f'{sector}业务，收入不能代替盈利质量', detail=growth + watch,
                    questions=questions, watch=watch, capital_ids=['finance'] if capital else [])
    physical = [] if view else _volumes(report, year, include_conflicts=True)
    volumes = [item for item in physical if not item.stock_conflict]
    history = None if view else _history(report, prior_reports, revenue)
    previous, previous_report = history or ({}, None)
    prior = previous.get('revenue')
    direct = filing_review.direct_cash(report, facts, year)
    if direct and 'capex' in direct[0] and not facts.get('capex'):
        facts['capex'] = Pair(*direct[0]['capex'], direct[1])
    if not view and 'capex' not in facts:
        facts['capex'] = _annual_capex(report, facts.get('cashflow'))
    economics = _economics(facts, bool(view))
    cash = _cash(facts, bool(view))
    pressure = _cash_pressure(facts)
    gap = _profit_gap(facts)
    watch = _CHECKS.get(sector, '下期收入和经营现金能否同向？若应收和库存持续快于收入，先查订单交付与回款。')
    title = '收入增长，先看毛利和现金' if revenue.growth > 0 else '收入没有增长，先看盈利是否稳住'
    if prior:
        growth = f'收入增速从上年的 {prior.growth:+.2f}% 变为本年的 {revenue.growth:+.2f}%。'
        if prior.growth < 0 < revenue.growth:
            title = '收入由降转升，是复苏还是低基数？'
            growth += f'与两年前相比，收入变化为 {(revenue.now / prior.before - 1) * 100:+.2f}%。'
            watch = '下期销量和经营现金能否同时恢复？仅靠上年基数低，不能证明需求反转。'
        elif prior.growth > 0 > revenue.growth:
            title = '收入由升转降，先查订单与交付'
        elif revenue.growth > 0 and prior.growth > revenue.growth:
            title = '收入仍在增长，但速度慢了'
        elif revenue.growth < 0 and prior.growth < 0:
            title = '收入连续收缩，先看现金压力'
    if economics and not prior:
        scale, efficiency, _ = economics
        if revenue.growth < 0 and scale < 0 < efficiency and scale + efficiency > 0:
            title = '收入收缩，毛利率却撑起了毛利额'
        elif revenue.growth > 0 and scale > 0 > efficiency:
            title = '收入扩大，每元收入留下的毛利却少了'
        elif revenue.growth > 0 and scale > 0 and efficiency > 0:
            title = '规模与毛利率一起抬升'
    detail = growth
    if economics:
        scale, efficiency, _ = economics
        detail += f'毛利合计约{"增加" if scale+efficiency >= 0 else "减少"} {money(abs(scale+efficiency))}，其中毛利率变化贡献 {money(efficiency)}。'
    elif cash:
        detail += cash['detail'].split('。')[0] + '。'
    selected = profit_outlook.target(facts)
    if not prior and not economics and not cash and not physical and not gap and not selected and not any(
            facts.get(key) and facts[key].before is not None for key in ('fixed_assets', 'construction', 'research', 'profit')):
        return None
    boundary = '公司收入不是行业景气指数。缺少可比的行业供需和价格序列，不能据此确定周期高低点。'
    signal = _question('cycle', '收入变化能证明行业反转吗？', growth, boundary + watch,
                       revenue.sources + (prior.sources if prior else []) + sector_sources)
    questions = [signal]
    recheck = _recheck(facts, previous)
    if recheck:
        title, detail = '上年的占款压力有所缓解', recheck['detail']
        watch = '下期现金能否继续跟上扣非利润？若应收账龄拉长或主要靠延后付款，改善就要打折。'
        questions.insert(0, recheck)
    if pressure and (not prior or facts['cashflow'].now < 0 or facts.get('capex')):
        title, cash_detail, watch = pressure
        detail = growth + cash_detail
        if facts.get('profit'):
            cash['sources'].extend(facts['profit'].sources)
    unit_margin = None
    earlier = _volumes(previous_report, year - 1) if previous_report and physical else []
    if volumes:
        title, volume_summary, watch, volume = _volume_signal(volumes, earlier, sector, facts)
        detail = volume_summary
        if pressure:
            detail += pressure[1].split('。')[0] + '。'
        elif facts.get('cashflow') and facts['cashflow'].growth is not None:
            detail += f'公司经营现金流净额同比 {facts["cashflow"].growth:+.2f}%。'
        if sector != '酒类':
            volume['limit'] += _CHECKS.get(sector, '')
        volume['sources'].extend(sector_sources)
        questions.insert(0, volume)
    if physical:
        unit_margin = _unit_margin(report, physical, products, revenue)
        if unit_margin:
            questions.insert(1, unit_margin)
    spending = operating_lenses.investment(facts)
    bridge = operating_lenses.verified_bridge(report, facts) if not view else None
    settlement = operating_lenses.settlement(facts, bridge)
    expenses = operating_lenses.expenses(facts) if not view else None
    turnover = operating_lenses.turnover(facts, previous, recheck)
    returns = operating_lenses.returns(report, year, facts) if not view else None
    insights = [item for item in (settlement, turnover, expenses, spending, returns) if item]
    if spending and spending.watch and not volumes and not recheck:
        watch = spending.watch
        detail += spending.summary
        insights = [spending, *[item for item in insights if item != spending]]
    if settlement and settlement.watch and volumes and not pressure and not settlement.headline:
        detail = volume_summary + settlement.summary
        watch = settlement.watch
    if recheck and turnover and turnover.summary and not turnover.headline and not pressure:
        title = '周转加快，上年的占款压力有所缓解'
        detail = turnover.summary + _conversion(facts)
        watch = '两项周转都加快，但不等于旧账已收回。若下期账龄拉长、减值增加，就要重新评估回款质量。'
        questions.remove(recheck)
        questions.insert(0, recheck)
    lead = next((item for item in insights if item.headline), None)
    if lead:
        title, detail, watch = lead.headline, lead.summary, lead.watch
        insights.remove(lead)
    position = 1 if questions[0]['id'] != 'cycle' else 0
    for item in reversed(insights):
        questions.insert(position, _question(item.key, item.title, item.detail, item.limit, item.sources))
    if lead:
        questions.insert(0, _question(lead.key, lead.title, lead.detail, lead.limit, lead.sources))
    if gap:
        title, watch, recurring = gap
        detail = recurring['detail']
        questions.insert(0, recurring)
    if selected:
        pricing, outlook = profit_outlook.read(selected, scope, facts, previous, economics, unit_margin, expenses)
        highlight = selected[2] != '落后' or not (lead or pressure or volumes or recheck or gap)
        if highlight:
            title, detail, watch = pricing.headline, pricing.summary, pricing.watch
        start = 0 if highlight else 1
        questions[start:start] = [_question(item.key, item.title, item.detail, item.limit, item.sources)
                                  for item in (pricing, outlook)]
    if unit_margin:
        unit_margin.pop('comparison')
    review = profit_outlook.review(facts, previous)
    if review:
        questions.insert(min(2, len(questions)), _question(review.key, review.title, review.detail, review.limit, review.sources))
    if economics:
        questions.append(economics[2])
    if cash:
        questions.append(cash)
    checks, summary = financial_checks.cross_checks(facts, bool(view))
    questions.extend(_question(item.key, item.title, item.detail, item.limit, item.sources) for item in checks)
    reading = dict(scope=scope, title=title, detail=detail, questions=questions, watch=watch)
    capital = capital_review.analyze(report, facts, previous, bridge, sector)
    if capital:
        reading['capital_ids'] = [item['id'] for item in capital]
        questions.extend(capital)
    drivers = [] if view else growth_drivers.analyze(report, year, facts, physical, earlier, unit_margin)
    if drivers:
        reading['driver_ids'] = [item['id'] for item in drivers]
        questions.extend(drivers)
    audit = filing_review.review(report, previous_report, facts, direct)
    if audit:
        reading['review_ids'] = [item['id'] for item in audit]
        for item in audit:
            question = _question(item['id'], item['title'], item['detail'] + item['alternative'], item['limit'], item['sources'])
            question.update(evidence=item['detail'], alternative=item['alternative'])
            if item.get('finding'):
                question['finding'] = item['finding']
            questions.append(question)
    if not view and (basis := filing_review.reverse_basis(facts)):
        reading['reverse_basis'] = basis
    tests = research_thesis.evaluate(facts, previous, bridge, economics, expenses)
    reading['perspectives'] = master_views.perspectives(facts, checks, economics, tests, audit=audit, direct=direct,
                                                       bridge=bridge, unit_margin=unit_margin, drivers=drivers + capital)
    reading['contrast'] = master_views.contrast(facts)
    for test in tests:
        question = _question(test.key, test.question, test.evidence + test.alternative, test.reversal, test.sources)
        question.update(finding=test.finding, evidence=test.evidence, alternative=test.alternative)
        if test.key == 'funding_test':
            question['scenario'] = {key: format(facts[key].now, 'f') for key in ('cashflow', 'capex')}
        questions.append(question)
    if tests:
        reading['thesis'] = tests[0].key
        reading['synthesis'] = research_thesis.synthesis(facts, tests)
        if tests[0].priority >= 85 and not (gap or selected or recheck or lead or spending and spending.watch):
            reading['watch'] = tests[0].reversal
    elif direct and revenue.now > 0:
        reading['thesis'] = 'collection_test'
    if summary:
        reading['cross_check'] = summary
    if facts.get('profit'):
        reading['market_reference'] = {'profit_yuan': format(facts['profit'].now, 'f')}
    return reading
