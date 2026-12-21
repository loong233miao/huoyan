"""Evidence-backed tests of growth claims, not company ratings."""

from app.narrative import money
from app.operating_lenses import Lens


def _change(amount):
    if not amount:
        return '持平'
    return ('增加 ' if amount > 0 else '减少 ') + money(abs(amount))


def _complete(*pairs):
    return all(pair and pair.before is not None for pair in pairs)


def profit_bridge(facts):
    profit, core = facts.get('profit'), facts.get('deducted_profit')
    if not _complete(profit, core):
        return None
    change = profit.now - profit.before
    recurring = core.now - core.before
    other = change - recurring
    detail = (f'归母净利润同比{_change(change)}。拆开看，扣非归母净利润{_change(recurring)}，'
              f'归母与扣非的差额{_change(other)}。')
    if change > 0 and recurring <= 0:
        conclusion = '归母利润增加，扣非后却没有增加。'
    elif change > 0 and other > recurring:
        conclusion = '归母利润增量中，超过一半来自非经常损益的变化。'
    elif change <= 0 and recurring > 0:
        conclusion = '归母利润没有增加，但扣非后反而改善。'
    elif change > 0:
        conclusion = '归母与扣非利润都在增加。'
    elif recurring < 0:
        conclusion = '扣非利润回落，不能只用非经常项目解释。'
    else:
        conclusion = '扣非利润持平，留意非经常损益的变化。'
    limit = '核对非经常性损益明细，差额不能直接归因于补助或处置。下期若扣非利润回落，就不能把本期改善外推。'
    if recurring <= 0:
        limit = '先查非经常性损益明细，不把差额都算成补助。若下期扣非利润和经营现金同步增加，再重新判断盈利改善。'
    return Lens('profit_bridge', '利润变化中，扣非和非经常项目各占多少？', detail, limit,
                profit.sources + core.sources, summary=conclusion)


def working_gap(facts, key, label):
    revenue, balance = facts['revenue'], facts.get(key)
    if not _complete(revenue, balance) or revenue.growth is None or balance.growth is None or balance.now < 0:
        return None
    gap = balance.growth - revenue.growth
    detail = (f'期末{label}账面价值同比 {balance.growth:+.2f}%，全年收入同比 {revenue.growth:+.2f}%，'
              f'增速差为 {gap:+.2f} 个百分点。')
    limit = ('先看信用期和期后回款。若回款追上且账龄没有拉长，账期错位比收款困难更值得考虑。'
             if key == 'receivables' else '对照订单、交付和跌价准备。若后续交付放量、库存回落，更像提前备货，不能据此判定滞销。')
    return Lens('gap_' + key, f'{label}和收入的增速相差多少？', detail, '期末余额不等于周转速度。' + limit,
                revenue.sources + balance.sources, summary=f'{label}增速高出收入 {gap:.2f} 个百分点。' if round(gap, 2) > 0 else '')


def cash_test(facts):
    cash, profit = facts.get('cashflow'), facts.get('profit')
    if not _complete(cash, profit):
        return None
    detail = f'归母净利润同比{_change(profit.now - profit.before)}，经营现金流净额同比{_change(cash.now - cash.before)}。'
    sources = profit.sources + cash.sources
    revenue, statement, net = (facts.get(key) for key in ('revenue', 'statement_revenue', 'total_profit'))
    if (_complete(revenue, statement, net) and min(net.now, net.before) > 0
            and (revenue.now, revenue.before) == (statement.now, statement.before)):
        detail += f'经营现金流净额 ÷ 合并净利润，从 {cash.before / net.before:.2f} 倍变为 {cash.now / net.now:.2f} 倍。'
        sources += revenue.sources + statement.sources + net.sources
    else:
        detail += '缺少可比的合并盈利基数，只比方向，不用归母利润代算净现比。'
    if cash.now < 0:
        summary = '经营现金仍是净流出。' if cash.before < 0 else '经营现金转为净流出。'
    elif profit.now > profit.before and cash.now <= cash.before:
        summary = '归母利润增加，经营现金却没跟上。'
    elif profit.now > profit.before and cash.now > cash.before:
        summary = '归母利润和经营现金同步增加。'
    else:
        summary = f'经营现金流净额同比{_change(cash.now - cash.before)}。'
    limit = ('若下期回款恢复且账龄没有拉长，结算时点可能解释这次背离；否则核对坏账准备和存货占款。'
             if cash.now <= 0 or cash.now <= cash.before else
             '若现金改善主要来自延后付款，而非销售回款，不能据此上调增长质量。对照应付账款和销售收现。')
    return Lens('cash_test', '利润变化有经营现金印证吗？', detail, limit, sources, summary=summary)


def cross_checks(facts, interim):
    bridge, cash = profit_bridge(facts), cash_test(facts)
    checks = [bridge, cash]
    if not interim:
        checks += [working_gap(facts, 'receivables', '应收账款'), working_gap(facts, 'inventory', '存货')]
    checks = [check for check in checks if check]
    if not checks:
        return [], ''
    gaps = [check for check in checks if check.key.startswith('gap_') and check.summary]
    if bridge and cash:
        core, flow = facts['deducted_profit'], facts['cashflow']
        if flow.now <= 0:
            summary = f'扣非利润同比{_change(core.now - core.before)}，经营现金流净额为 {money(flow.now)}。'
        elif core.now > core.before and flow.now > flow.before:
            summary = '扣非利润与经营现金同步增加。'
        elif core.now <= core.before and flow.now <= flow.before:
            summary = '扣非利润和经营现金都没有增加。'
        elif core.now > core.before:
            summary = '扣非利润增加，经营现金却没有增加。'
        else:
            summary = '经营现金增加，扣非利润却没有增加。'
    else:
        summary = (cash or bridge).summary if cash or bridge else ''
    if gaps:
        summary += gaps[0].summary
    return checks, summary
