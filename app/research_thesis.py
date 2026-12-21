"""Reconcile competing explanations using only matched, sourced statement amounts."""

from dataclasses import dataclass

from app.narrative import money


@dataclass(frozen=True)
class Test:
    key: str
    question: str
    finding: str
    evidence: str
    alternative: str
    reversal: str
    sources: list
    priority: int


def _change(amount):
    if not amount:
        return '持平'
    return ('增加 ' if amount > 0 else '减少 ') + money(abs(amount))


def _pairs(facts, *keys):
    pairs = [facts.get(key) for key in keys]
    if all(pair and pair.before is not None for pair in pairs):
        return pairs


def _history(facts, previous, key, label):
    pairs = _pairs(previous, 'revenue', key)
    if not pairs or any(previous[name].now != facts[name].before for name in ('revenue', key)):
        return '', []
    revenue, item = pairs
    if revenue.before <= 0:
        return '', []
    earliest = item.before / revenue.before
    middle = item.now / revenue.now
    latest = facts[key].now / facts['revenue'].now
    if middle < earliest and latest > middle:
        path = '回升但没回到两年前' if latest < earliest else '已恢复到两年前水平或更高'
    elif middle > earliest and latest < middle:
        path = '回落后仍高于两年前' if latest > earliest else '已回到两年前水平或更低'
    elif earliest < middle < latest:
        path = '连续两年提高'
    elif earliest > middle > latest:
        path = '连续两年下降'
    else:
        path = '至少一年持平'
    return (f'两份年报的上年数核对一致，三年{label}依次为 {earliest*100:.2f}%、{middle*100:.2f}%、{latest*100:.2f}%，{path}。',
            revenue.sources + item.sources)


def _funding(facts, previous):
    pairs = _pairs(facts, 'revenue', 'cashflow', 'capex')
    if not pairs:
        return None
    revenue, flow, spending = pairs
    if min(spending.now, spending.before) < 0 or not max(spending.now, spending.before):
        return None
    left = flow.now - spending.now
    old = flow.before - spending.before
    constant_spend = flow.now - spending.before
    scaled = revenue.now * flow.before / revenue.before
    constant_rate = scaled - spending.now
    rate = flow.now / revenue.now * 100
    floor = spending.now / revenue.now * 100
    trend, refs = _history(facts, previous, 'cashflow', '经营现金流净额占收入比')
    evidence = (f'购建后现金余量从 {money(old)} 变为 {money(left)}。按上期经营现金流净额占收入比，'
                f'收入变化对应现金{_change(scaled - flow.before)}；占比变化对应现金{_change(flow.now - scaled)}；'
                f'购建支出{_change(spending.now - spending.before)}。' + trend)
    alternative = (f'分别只改一项：购建额退回上期，余量为 {money(constant_spend)}；'
                   f'改为经营现金流净额占收入比退回上期、保留本期购建额，余量为 {money(constant_rate)}。')
    if left < 0:
        if constant_spend >= 0 and constant_rate >= 0:
            finding = '投入加码和现金效率下降一起压出缺口，单独撤掉任一项都能填平'
        elif constant_spend >= 0:
            finding = '维持原投入就能覆盖支出，只恢复上期现金效率却不够'
        elif constant_rate >= 0:
            finding = '换回上期投入仍有缺口，恢复上期现金效率才够用'
        else:
            finding = '只恢复上期投入或现金效率，都填不平缺口'
        reversal = (f'以本期收入和购建额为准，每百元收入的经营现金净额要从 {rate:.2f} 元提高到约 {floor:.2f} 元，'
                    f'还差 {money(-left)}。若下期只靠缩减购建填平缺口，不能算经营改善。')
    else:
        if constant_spend < 0:
            finding = '本期能覆盖购建，靠的是支出收缩，不能据此认定回款好转'
        elif constant_rate < 0:
            finding = '本期覆盖购建依赖更高的现金效率，退回上期水平就会有缺口'
        else:
            finding = '分别换回上期投入或现金效率，经营现金都仍能覆盖购建'
        reversal = (f'购建额不变时，经营现金净额可再减少 {money(left)}；每百元收入的经营现金净额低于约 {floor:.2f} 元就会出现缺口。'
                    '须区分维持性投入与扩产，余量不是可分红现金。')
    return Test('funding_test', '现金够不够用，关键是投入还是经营效率？', finding, evidence, alternative, reversal,
                revenue.sources + flow.sources + spending.sources + refs, 85 if min(left, constant_spend, constant_rate) < 0 else 35)


def _settlements(facts, bridge):
    if not bridge:
        return None
    values, sources = bridge
    keys = ('receivables', 'inventory', 'payables')
    if any(key not in values or None in values[key] for key in keys):
        return None
    flow = facts['cashflow']
    delta = flow.now - flow.before
    debtors, stock, creditors = [values[key][0] - values[key][1] for key in keys]
    profit = facts['total_profit'].now - facts['total_profit'].before
    other = delta - profit - debtors - stock - creditors
    net = debtors + stock + creditors
    normal = flow.now - net
    if delta > 0 and delta <= creditors:
        finding = '应付多贡献的现金已抵得上全部增量，现金增长不能证明收款加快'
    elif delta > 0 and delta <= net:
        finding = '若营运资金贡献不再增加，经营现金就没有增长'
    elif delta <= 0 and delta > net:
        finding = '营运资金拖累掩盖了改善，去掉三项变动后经营现金反而增加'
    elif delta <= 0 and delta > creditors:
        finding = '应付贡献减少足以改变现金走势，不能只怪客户回款'
    elif delta > 0 and net < 0:
        finding = '营运资金比上年更占钱，经营现金仍有增长'
    elif delta > 0:
        finding = '经营现金的增长不只靠营运资金变化'
    else:
        finding = '即使排除营运资金变动，经营现金仍没有增长'
    evidence = (f'经营现金净额同比{_change(delta)}。从合并净利润出发，利润本身{_change(profit)}；'
                f'经营性应收、存货、经营性应付对现金的贡献分别{_change(debtors)}、{_change(stock)}、{_change(creditors)}；'
                f'其余调节及尾差合计{_change(other)}。')
    alternative = (f'若只把应付贡献固定在上年，经营现金为 {money(flow.now - creditors)}。若三项贡献都固定在上年，'
                   f'则为 {money(normal)}，比上年{_change(normal - flow.before)}。两种测算不能相加。')
    reversal = ('若下期应付不再多贡献现金，经营现金仍增长且应收占款减轻，才有更强的回款证据。'
                if creditors > 0 else '若下期应收与存货占款减轻后，经营现金仍未改善，应转查利润和其他调节项。')
    reversal += '调节项不是期末余额，经营性应付也不等于拖欠供应商。'
    flips = (delta > 0) != (delta - net > 0) or (delta > 0) != (delta - creditors > 0)
    return Test('cash_bridge_test', '把结算节奏固定在上年，现金还会增长吗？', finding, evidence, alternative,
                reversal, sources, 95 if flips else 65)


def _earnings(facts, previous):
    pairs = _pairs(facts, 'revenue', 'profit', 'deducted_profit')
    if not pairs:
        return None
    revenue, profit, core = pairs
    change = profit.now - profit.before
    recurring = core.now - core.before
    other = change - recurring
    scaled = revenue.now * core.before / revenue.before
    scale, margin = scaled - core.before, core.now - scaled
    trend, refs = _history(facts, previous, 'deducted_profit', '扣非归母净利率')
    evidence = (f'归母净利润同比{_change(change)}。按上期扣非归母净利率，收入规模变化使扣非利润{_change(scale)}；'
                f'净利率变化再使扣非利润{_change(margin)}；归母与扣非的差额{_change(other)}。' + trend)
    alternative = (f'若非经常损益保持上期水平，归母利润将同比{_change(recurring)}。'
                   f'若只把扣非净利率换回上期，本期扣非利润为 {money(scaled)}，实际为 {money(core.now)}。')
    if change > 0 and recurring <= 0:
        finding = '剔除非经常损益的变化，归母增长就消失了'
    elif change <= 0 and recurring > 0:
        finding = '归母没有增长，扣非后的改善却被非经常损益掩盖了'
    elif recurring > 0 and margin < 0:
        finding = '扣非利润增加靠规模，单位收入的盈利反而下滑'
    elif recurring > 0 and scale <= 0:
        finding = '扣非利润改善靠利润率，而不是规模贡献'
    elif recurring > 0:
        finding = '扣非利润增量更多来自收入规模' if scale > margin else '扣非利润增量更多来自利润率改善' if margin > scale else '规模与利润率对扣非增量贡献相同'
    elif margin < 0:
        finding = '扣非利润没增加，单位收入的盈利也在下滑'
    else:
        finding = '扣非利润没有增长，但单位收入的盈利并未下滑'
    floor = core.before / revenue.now * 100
    reversal = (f'按本期收入算，扣非净利率高于约 {floor:.2f}% 才能超过上期扣非利润，实际为 {core.now/revenue.now*100:.2f}%。'
                '归母与扣非的差额不等于补助。若下期扣非利润与归母利润重新同向，再核对改善是否持续。')
    flips = (change > 0) != (recurring > 0)
    return Test('earnings_test', '利润变化靠规模、利润率，还是非经常损益？', finding, evidence, alternative, reversal,
                revenue.sources + profit.sources + core.sources + refs, 100 if flips else 75 if scale * margin < 0 else 45)


def _margins(facts, economics, fees):
    if not economics:
        return None
    scale, efficiency, gross = economics
    revenue = facts['revenue']
    delta = scale + efficiency
    sources = gross['sources']
    metric = '毛利'
    evidence = f'按上期毛利率，收入规模变化使毛利{_change(scale)}；按本期收入，毛利率变化使毛利{_change(efficiency)}。'
    if fees:
        extra = sum(facts[key].now - facts[key].before for key in ('selling', 'administrative', 'research', 'financial'))
        delta -= extra
        evidence += f'四费合计{_change(extra)}，毛利减四费同比{_change(delta)}。'
        sources = fees.sources
        metric = '毛利减四费'
    base = delta - efficiency
    if delta > 0 >= base:
        finding = f'{metric}改善靠毛利率抬升，只有规模变化还不够' if not fees else '毛利率一旦退回上期，扣完四费就没有增量'
    elif delta <= 0 < base:
        finding = f'毛利率下滑抵消了{metric}原本能有的增量'
    elif delta > 0:
        finding = f'即便毛利率退回上期，{metric}仍会增加'
    else:
        finding = f'把毛利率换回上期，{metric}也没有增加'
    alternative = '保留本期收入' + ('和四费' if fees else '') + f'，只把毛利率换回上期，{metric}将同比{_change(base)}。'
    direction = '下滑超过' if delta >= 0 else '至少回升'
    result = '就会低于上期' if delta >= 0 else '才可回到上期'
    reversal = (f'其他项目不变，毛利率较本期{direction}约 {abs(delta)/revenue.now*100:.2f} 个百分点，{metric}{result}。'
                '这不是净利润。没有同产品售价和单位成本证据，不能认定定价权变化。')
    return Test('margin_test', '毛利率回到上期，经营改善还在吗？', finding, evidence, alternative, reversal,
                sources, 70 if (delta > 0) != (base > 0) else 30)


def _conversion(facts, previous, bridge):
    pairs = _pairs(facts, 'cashflow', 'deducted_profit')
    if not pairs:
        return None
    flow, core = pairs
    if min(core.now, core.before) <= 0:
        return None
    benchmark = flow.before / core.before
    expected = core.now * flow.before / core.before
    gap = flow.now - expected
    adjusted = flow.now
    sources = core.sources + flow.sources
    evidence = (f'每 100 元扣非归母利润对应的经营现金净额从 {benchmark*100:.2f} 元变为 {flow.now/core.now*100:.2f} 元。'
                f'若保持上期比例，本期对应 {money(expected)}，实际为 {money(flow.now)}。')
    alternative = ''
    if bridge:
        amounts, refs = bridge
        payable = amounts.get('payables')
        if payable and None not in payable:
            adjusted -= payable[0] - payable[1]
            sources += refs
            alternative = f'只把应付的现金贡献换回上年，经营现金变为 {money(adjusted)}，每百元扣非利润对应 {adjusted/core.now*100:.2f} 元。'
    prior = _pairs(previous, 'cashflow', 'deducted_profit')
    if prior and prior[0].now == flow.before and prior[1].now == core.before and prior[1].before > 0:
        earlier = prior[0].before / prior[1].before
        evidence += f'两年前这一数字是 {earlier*100:.2f} 元。'
        sources += prior[0].sources + prior[1].sources
        if earlier > benchmark and gap > 0:
            evidence += '只收回了部分跌幅。' if flow.now < core.now * earlier else '已回到两年前水平或更高。'
    if not alternative:
        alternative = (f'与上期比例对应的金额相比，本期{_change(gap)}。未取得两期可勾稽的应付贡献，'
                       '不能分清现金变化来自销售收款还是采购付款。')
    if gap > 0 and adjusted <= expected:
        finding = '现金相对扣非利润的改善，经不起应付贡献回落的检验'
    elif gap <= 0 and adjusted > expected:
        finding = '现金相对扣非利润偏弱，换回应付贡献后却高于上期比例'
    elif gap < 0 and flow.now > flow.before and core.now > core.before:
        finding = '扣非利润和经营现金都增加，但每百元利润对应的现金反而更少'
    elif gap > 0 and core.now < core.before and flow.now <= flow.before:
        finding = '现金比例提高了，但扣非利润收缩，经营现金也没增加'
    elif gap > 0 and adjusted != flow.now:
        finding = '剔除应付贡献的变化，每百元扣非利润对应的现金仍在改善'
    elif gap > 0:
        finding = '每百元扣非利润对应的经营现金提高了，还不能归因于回款'
    else:
        finding = '每百元扣非利润对应的经营现金没有提高'
    reversal = ('若下期应付不再多贡献现金而这一比例仍提高，且应收账龄缩短，才更支持回款改善。'
                '合并经营现金与扣非归母利润口径不同，这只是对照，不是净现比。')
    flips = (gap > 0) != (adjusted > expected)
    divergence = flow.now > flow.before and core.now > core.before and gap < 0
    return Test('conversion_test', '现金跟得上扣非利润吗？排除应付后呢？', finding, evidence, alternative,
                reversal, sources, 98 if flips else 80 if divergence else 55 if adjusted != flow.now else 25)


def evaluate(facts, previous, bridge, economics, fees):
    if facts['revenue'].now <= 0 or facts['revenue'].before <= 0:
        return []
    tests = [_funding(facts, previous), _settlements(facts, bridge), _earnings(facts, previous),
             _margins(facts, economics, fees), _conversion(facts, previous, bridge)]
    return sorted((item for item in tests if item), key=lambda item: item.priority, reverse=True)


def synthesis(facts, tests):
    by_key = {test.key: test for test in tests}
    funding = by_key.get('funding_test')
    earnings = by_key.get('earnings_test')
    conversion = by_key.get('conversion_test')
    settlement = by_key.get('cash_bridge_test')
    margin = by_key.get('margin_test')
    if len(tests) < 2:
        return None
    flow, core, spend = (facts.get(key) for key in ('cashflow', 'deducted_profit', 'capex'))
    primary = tests[0]
    if primary == funding:
        other = earnings or margin or conversion
        if not other:
            return None
        result = flow.now - spend.now
        if earnings:
            premise = f'扣非利润同比{_change(core.now - core.before)}'
        else:
            premise = other.finding
        conclusion = f'{premise}。扣除购建后还有 {money(-result)} 缺口' if result < 0 else f'{premise}。购建后余量为 {money(result)}'
        check = f'按本期购建额，经营现金净额至少需达到 {money(spend.now)}。若只靠推迟投入才够用，不能当作收款改善。'
    elif primary == earnings and conversion:
        other = conversion
        conclusion = f'{primary.finding}。经营现金净额同比{_change(flow.now - flow.before)}'
        check = other.finding + '。' + primary.reversal.split('。')[0] + '。'
    elif primary in (conversion, settlement) and earnings:
        other = earnings
        conclusion = f'{earnings.finding}。{primary.finding}'
        check = primary.reversal.split('。')[0] + '。'
    elif primary == margin and earnings:
        other = earnings
        conclusion = f'{primary.finding}。{earnings.finding}'
        check = '毛利与扣非利润之间还隔着费用、减值及税负。如果两者不同向，应先核对这些项目。'
    else:
        return None
    return dict(conclusion=conclusion, check=check, tests=[primary.key, other.key])
