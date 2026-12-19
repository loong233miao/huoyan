"""Cross-check operating explanations against comparable, cited financial statements."""

from dataclasses import dataclass

from app.narrative import money
from app.periodic import dec, statement_pairs, text_evidence


@dataclass(frozen=True)
class Lens:
    key: str
    title: str
    detail: str
    limit: str
    sources: list
    headline: str = ''
    summary: str = ''
    watch: str = ''


def _change(amount):
    if not amount:
        return '不变'
    return ('增加 ' if amount > 0 else '减少 ') + money(abs(amount))


def _complete(*pairs):
    return all(pair and pair.before is not None for pair in pairs)


def _sources(*pairs):
    return [source for pair in pairs for source in pair.sources]


def _values(row):
    return dec(row.get('current')), dec(row.get('previous'))


def verified_bridge(report, facts):
    cash, profit = facts.get('cashflow'), facts.get('total_profit')
    bridge = report.get('bridge') or {}
    if not _complete(cash, profit) or bridge.get('status') != 'balanced' or bridge.get('unit') != '元':
        return None
    if not bridge.get('checks') or not all(check.get('ok') is True for check in bridge['checks']):
        return None
    rows = bridge.get('rows', [])
    by_key = {row['id']: row for row in rows}
    if len(by_key) != len(rows) or not {'net_profit', 'payables'} <= by_key.keys():
        return None
    total = bridge.get('total') or {}
    if _values(total) != (cash.now, cash.before) or _values(by_key['net_profit']) != (profit.now, profit.before):
        return None
    pages = {(page.get('id'), page.get('page')) for page in text_evidence(report)}
    refs = _sources(cash, profit)
    for row in [*rows, total]:
        page, evidence = row.get('page'), row.get('evidence_id')
        if not evidence or not isinstance(page, int) or page < 1 or (evidence, page) not in pages:
            return None
        refs.append(dict(report_id=report['id'], page=page, evidence_id=evidence))
    for side, expected in [('current', cash.now), ('previous', cash.before)]:
        amounts = [dec(row.get(side)) for row in rows if row.get(side) is not None]
        if None in amounts or abs(sum(amounts) - expected) > 1:
            return None
    return {key: _values(row) for key, row in by_key.items()}, refs


def settlement(facts, bridge):
    if not bridge:
        return None
    amounts, refs = bridge
    cash = facts['cashflow']
    now, before = amounts['payables']
    if now is None or before is None:
        return None
    contribution = now - before
    adjusted = cash.now - contribution
    delta = cash.now - cash.before
    detail = (f'经营现金流净额从 {money(cash.before)} 变为 {money(cash.now)}，同比{_change(delta)}。'
              f'其中，经营性应付项目对现金的贡献从 {money(before)} 变为 {money(now)}，同比{_change(contribution)}。')
    scenario = f'若经营性应付对现金的贡献与上年相同，本年经营现金流净额为 {money(adjusted)}，比上年{_change(adjusted - cash.before)}。'
    summary = f'本年经营现金流净额 {money(cash.now)}，同比{_change(delta)}。' + scenario
    headline, watch = '', ''
    if delta > 0 and adjusted <= cash.before:
        headline = '扣掉应付多贡献的部分，经营现金就没增长'
        watch = '下期经营性应付不再多贡献现金时，回款能否接上？先看客户实际付款与供应商结算节奏。'
    elif delta > 0 and contribution > 0:
        detail += f'应付贡献的增量相当于经营现金增量的 {contribution / delta * 100:.1f}%。'
        watch = '应付贡献只能解释部分增量，还不能断定回款加快。下期看库存能否消化、应收能否收回。'
    elif delta < 0 and adjusted >= cash.before:
        headline = '现金流下降，先分清应付变化和客户回款'
        watch = '下期应付贡献恢复后，若现金仍走弱，再看应收账龄和库存占款。'
    limit = '只改变现金流量表的一项调节数，其他项目不动。经营性应付不只含供应商货款，不能由此认定延付或议价能力。'
    return Lens('settlement', '应付变化对经营现金影响有多大？', detail + scenario, limit, refs,
                headline, summary, watch)


def expenses(facts):
    labels = {'selling': '销售费用', 'administrative': '管理费用', 'research': '研发费用', 'financial': '财务费用'}
    revenue, statement, cost = (facts.get(key) for key in ('revenue', 'statement_revenue', 'cost'))
    fees = [facts.get(key) for key in labels]
    if not _complete(revenue, statement, cost, *fees) or min(cost.now, cost.before) < 0:
        return None
    if (revenue.now, revenue.before) != (statement.now, statement.before):
        return None
    gross = revenue.now - cost.now
    old_gross = revenue.before - cost.before
    gain = gross - old_gross
    changes = {name: pair.now - pair.before for name, pair in zip(labels.values(), fees)}
    increase = sum(changes.values())
    retained = gain - increase
    largest = max(changes, key=changes.get) if increase > 0 else min(changes, key=changes.get)
    summary = (f'毛利{_change(gain)}，销售、管理、研发和财务费用合计{_change(increase)}。'
               f'其中{largest}{_change(changes[largest])}。扣完四费后，剩下的毛利{_change(retained)}。')
    headline, watch = '', ''
    if gain > 0 and retained <= 0:
        headline = '毛利多了，新增费用却把增量吃掉了'
        watch = {'销售费用': '如果是开拓渠道，下期新增毛利能否覆盖获客投入？若仍靠加大投放换收入，增长就更贵了。',
                 '研发费用': '研发费用上升未必是低效。下期看新品交付和新增毛利，另核对资本化比例有没有变。',
                 '财务费用': '先分开利息和汇兑影响。如果汇率影响消退后费用仍高，再核对融资成本。',
                 '管理费用': '下期收入增长后，管理费用率能否回落？先区分一次性激励与持续增加的固定成本。'}[largest]
    elif gain < 0 and retained >= 0:
        headline = '费用下降抵消了毛利下滑'
        watch = f'如果{largest}不再下降，销量或单位毛利能否接力？缩减支出不等于需求恢复。'
    detail = summary + f'毛利减四费从 {money(old_gross - sum(pair.before for pair in fees))} 变为 {money(gross - sum(pair.now for pair in fees))}。'
    if changes[largest]:
        scenario = f'若{largest}与上年相同，其余项目不变，毛利减四费将同比{_change(retained + changes[largest])}。'
        detail += scenario
        if headline:
            summary += scenario
    if retained < 0 and revenue.now > 0:
        detail += f'若收入和四费维持本期水平，毛利率需再提高 {-retained / revenue.now * 100:.2f} 个百分点，才能补回差额。'
    limit = '这不是营业利润，尚未计入税金及附加、减值、其他收益等。财务费用可为负，研发费用不代表全部研发投入。'
    return Lens('expenses', '扣掉四项费用，毛利还剩多少？', detail, limit, _sources(revenue, statement, cost, *fees),
                headline, summary, watch)


def turnover(facts, previous, recheck):
    if not previous:
        return None
    detail, sources, slower, faster = [], [], [], []
    for key, denominator, label in [('receivables', 'revenue', '应收账款'), ('inventory', 'cost', '存货')]:
        balance, prior = facts.get(key), previous.get(key)
        flow, old_flow = facts.get(denominator), previous.get(denominator)
        if not _complete(balance, prior, flow, old_flow) or balance.before != prior.now or flow.before != old_flow.now:
            continue
        if min(balance.now, balance.before, prior.before) < 0 or min(flow.now, flow.before) <= 0:
            continue
        if key == 'inventory':
            statements = [group.get('statement_revenue') for group in (facts, previous)]
            if not _complete(*statements) or any((item.now, item.before) != (group['revenue'].now, group['revenue'].before)
                                                for item, group in zip(statements, (facts, previous))):
                continue
            sources += _sources(*statements)
        old_days = (prior.now + prior.before) / 2 / old_flow.now * 365
        days = (balance.now + balance.before) / 2 / flow.now * 365
        detail.append(f'{label}周转天数约从 {old_days:.1f} 天变为 {days:.1f} 天。')
        if round(days, 1) > round(old_days, 1):
            slower.append(label)
        elif round(days, 1) < round(old_days, 1):
            faster.append(label)
        sources += _sources(balance, prior, flow, old_flow)
    if not detail:
        return None
    summary = ''.join(detail)
    headline, watch = '', ''
    if slower:
        detail.append('、'.join(slower) + '周转变慢，期末余额增速未必能反映全年占款。')
        if recheck:
            headline = '期末占款相对减轻，全年周转却有放慢'
            summary = '期末应收和存货增速都低于收入，但用年初年末均值估算，' + summary
            watch = '看期后收款、库存销售与减值，区分集中交付和持续积压。不能只凭期末余额认定全年效率提高。'
            sources += recheck['sources']
    elif len(faster) == 2:
        detail.append('两项周转都加快，比单看期末余额更支持资金使用效率改善。')
    else:
        summary = ''
    limit = '用两年各自的期初期末均值，分别除以营业收入或营业成本再乘 365。收入不是赊销额，季节性也会扰动估算；用期后回款、销售和减值验证。'
    return Lens('turnover', '收钱和卖货的速度变了吗？', ''.join(detail), limit, sources, headline, summary, watch)


def returns(report, year, facts):
    revenue, equity, profit = (facts.get(key) for key in ('revenue', 'equity', 'profit'))
    if not _complete(revenue, equity, profit) or min(equity.now, equity.before, revenue.now) <= 0:
        return None
    pages = text_evidence(report)
    tables = statement_pairs(report, pages, dict(year=year, quarter=4, half_year=False))
    sheets = [rows for name, rows in tables if name == '资产负债表' and 'assets' in rows]
    if len(sheets) != 1:
        return None
    sheet = sheets[0]
    anchors = [key for key in ('inventory', 'receivables') if key in sheet and facts.get(key)]
    if not anchors:
        return None
    sources = _sources(revenue, profit, equity)
    for key in anchors:
        if (facts[key].now, facts[key].before) != (dec(sheet[key]['value']), dec(sheet[key]['previous'])):
            return None
        sources += facts[key].sources + sheet[key]['sources']
    assets = sheet['assets']
    sources += assets['sources']
    locations = {(page.get('id'), page.get('page')) for page in pages}
    if any(not ref.get('evidence_id') or not isinstance(ref.get('page'), int) or ref['page'] <= 0 or
           (ref['evidence_id'], ref['page']) not in locations for ref in sources):
        return None
    now, before = dec(assets['value']), dec(assets['previous'])
    if now is None or before is None or min(now, before) <= 0:
        return None
    average_assets = (now + before) / 2
    average_equity = (equity.now + equity.before) / 2
    margin = profit.now / revenue.now
    velocity = revenue.now / average_assets
    multiplier = average_assets / average_equity
    detail = (f'归母净利率 {margin * 100:.2f}% × 总资产周转 {velocity:.2f} 次 × 资产相对归母权益 {multiplier:.2f} 倍，'
              f'按首尾均值估算的归母 ROE 为 {profit.now / average_equity * 100:.2f}%。')
    detail += f'每百元平均资产对应归母利润 {profit.now / average_assets * 100:.2f} 元。'
    detail += f'假设资产周转不变、权益倍数不变，归母净利率每下降 1 个百分点，估算 ROE 就下降 {velocity * multiplier:.2f} 个百分点。'
    limit = '不是披露的加权平均净资产收益率。倍数还包含经营负债、少数股东权益等影响，不能当成借款倍数；判断持续性还要看周转和现金。'
    return Lens('returns', '股东回报对利润率变化有多敏感？', detail, limit, sources)


def investment(facts):
    cash, capex = facts.get('cashflow'), facts.get('capex')
    if not _complete(cash, capex) or min(capex.now, capex.before) < 0:
        return None
    residual = cash.now - capex.now
    fixed = cash.now - capex.before
    summary = f'若购建支出维持上年同期水平，仍有缺口 {money(-fixed)}。' if fixed < 0 else f'若购建支出维持上年同期水平，本期可剩 {money(fixed)}。'
    detail = (f'经营现金同比{_change(cash.now - cash.before)}，购建支出同比{_change(capex.now - capex.before)}。'
              f'扣除购建支出后，余量从 {money(cash.before - capex.before)} 变为 {money(residual)}。' + summary)
    headline, watch = '', ''
    if residual < 0 and fixed >= 0:
        watch = '本期若不增加投入，经营现金就够用。下期看新增毛利和现金能否跟上折旧与投入，先区分维护、更新和扩产。'
    elif residual < 0:
        watch = '即使不增加投入也有缺口。先看回款和存货能否释放现金，不能只用扩产解释。'
    elif fixed < 0:
        headline = '购建支出下降，才使经营现金够用'
        summary = f'本期扣除购建支出后余量为 {money(residual)}。' + summary
        watch = '若购建支出恢复到上年同期水平，经营现金还能覆盖吗？少花钱不代表回款改善。'
    limit = '只把购建额固定在上年同期，并未估计项目回报。购建支出未区分维持和扩张，余量不是可分红现金。'
    return Lens('investment', '现金余量变化，主要是经营还是投入？', detail, limit, _sources(cash, capex),
                headline, summary, watch)
