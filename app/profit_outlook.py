"""Test whether revenue growth still translates to comparable earnings."""

from decimal import Decimal

from app.narrative import money
from app.operating_lenses import Lens


def _signal(revenue, profit):
    if not profit or profit.growth is None or revenue.growth <= 0 or profit.growth >= revenue.growth:
        return None
    if profit.now < 0:
        return '转亏'
    if profit.growth <= 0:
        return '不增'
    if profit.growth <= 3 and revenue.growth - profit.growth >= 2:
        return '近乎持平'
    if revenue.growth - profit.growth >= 10 and 2 * profit.growth <= revenue.growth:
        return '落后'


def target(facts):
    revenue = facts['revenue']
    candidates = [('profit', '归母'), ('deducted_profit', '扣非归母')]
    lag = None
    for key, label in candidates:
        signal = _signal(revenue, facts.get(key))
        if signal:
            if signal != '落后':
                return key, label, signal
            lag = lag or (key, label, signal)
    return lag


def review(facts, previous):
    selected = target(previous) if previous else None
    revenue = facts['revenue']
    if not selected or revenue.now <= 0:
        return None
    key, label, _ = selected
    profit, prior = facts.get(key), previous[key]
    if not profit or profit.before != prior.now or prior.now <= 0:
        return None
    old, now = profit.before / revenue.before, profit.now / revenue.now
    floor = profit.before / revenue.now
    detail = (f'上年收入增长 {previous["revenue"].growth:.2f}%，{label}净利润同比 {prior.growth:+.2f}%。'
              f'本年收入同比 {revenue.growth:+.2f}%，按实际收入重算，要保住上年利润，{label}净利率需达到 {floor*100:.2f}%。'
              f'实际从 {old*100:.2f}% 变为 {now*100:.2f}%，利润同比 {profit.growth:+.2f}%。')
    if now > old and profit.now < profit.before:
        detail += '利润率回升仍没抵过收入收缩。利润减少了，但并非利润率继续恶化。'
    elif now > old:
        detail += '利润率修复，继续走弱的担忧没有兑现。'
    elif profit.now > profit.before:
        detail += '规模增长保住了利润增量，但利润率没修复，收入放慢时压力仍在。'
    else:
        detail += '利润没有增长，利润率也未修复。'
    refs = revenue.sources + profit.sources + previous['revenue'].sources + prior.sources
    return Lens('profit_review', '上年利润跟不上收入，今年好转了吗？', detail,
                '用两期年报重算上年的风险信号，不是当时的预测记录，也不据此推断股价。', refs)


def _mechanism(facts, economics, unit, expenses, refs):
    revenue = facts['revenue']
    if not economics:
        return '缺少可比毛利率，还不能把利润压力归因于议价。', '核对同类产品的售价、成本和费用率。', ''
    _, effect, bridge = economics
    refs.extend(bridge['sources'])
    gross_change = effect / revenue.now * 100
    evidence = f'毛利率变动 {gross_change:+.2f} 个百分点。'
    fee_driver = None
    if expenses:
        labels = {'selling': ('销售费用', '获客成本能否摊薄'), 'research': ('研发费用', '新品交付能否覆盖研发增量'),
                  'financial': ('财务费用', '利息和汇兑压力能否缓解'), 'administrative': ('管理费用', '管理费用率能否回落')}
        changes = {key: (facts[key].now / revenue.now - facts[key].before / revenue.before) * 100 for key in labels}
        refs.extend(expenses.sources)
        total = sum(changes.values())
        evidence += f'四费率变动 {total:+.2f} 个百分点。'
        if total >= Decimal('.05'):
            key = max(changes, key=changes.get)
            name, watch = labels[key]
            evidence += f'{name}率上升 {changes[key]:.2f} 个百分点，增幅最大。'
            if gross_change <= Decimal('-.05') and total >= -gross_change / 2:
                return (f'毛利率下降 {-gross_change:.2f} 个百分点，四费率上升 {total:.2f} 个百分点，利润承压不只在卖价，{name}率上升最多。',
                        f'若{name}率回落仍不见改善，再核对同品售价和成本。', evidence)
            if total > abs(gross_change):
                fee_driver = (f'四费率上升比毛利率变化更明显，先看{name}，不能直接归因于议价。', f'看{watch}。')
    if fee_driver:
        return *fee_driver, evidence
    if gross_change < Decimal('-.05'):
        if unit:
            refs.extend(unit['sources'])
            name, volume, price, unit_cost, unit_profit = unit['comparison']
            if unit_profit >= 0:
                return f'{name}单位毛利没有下降，先查低毛利业务占比。', '若结构恢复后毛利率回升，议价走弱的解释就弱了。', evidence
            if price < Decimal('-.05') and volume > 0:
                return (f'{name}销量增加，均价却降了 {abs(price):.2f}%，单位毛利也在降，有以价换量的迹象。',
                        '若销量不退、单位毛利回升，议价压力就可能缓解。', evidence)
            if unit_cost > 0:
                return (f'{name}单位成本上升，售价没能完全覆盖，可能存在成本转嫁压力。',
                        '看原料回落或提价后，单位毛利能否修复。', evidence)
        return (f'毛利率下降 {abs(gross_change):.2f} 个百分点，议价可能承压，也可能是成本上升或低毛利产品占比提高。',
                '若同类产品守住销量且单位毛利回升，就要重估议价压力。', evidence)
    return ('毛利率基本守住了，议价走弱的证据不足。先查费用、减值和税负。',
            '若费用率回落后利润仍跟不上，再看减值和税负。', evidence)


def _scenario(scope, revenue, profit, label, watch):
    year, period = scope.removesuffix('同比').split(' 年 · ')
    next_period = f'{int(year) + 1} 年{period}'
    growth = round(revenue.growth, 2) if Decimal('.01') <= revenue.growth <= 30 else Decimal(10)
    sales = revenue.now * (1 + growth / 100)
    margin, old = profit.now / revenue.now, profit.before / revenue.before
    intro = f'假设 {next_period}收入再增 {growth:.2f}% 至 {money(sales)}，'
    if profit.now <= 0:
        return (intro + f'若{label}净利率不变，利润为 {money(sales * margin)}。要扭亏为盈，净利率须从 {margin * 100:.2f}% 回到零以上。',
                f'光靠放量无法扭亏，先看{label}净利率能否转正。' + watch)
    floor = profit.now / sales * 100
    stress = sales * (2 * margin - old)
    direction = '转亏' if stress < 0 else ('少赚' if stress < profit.now else '不低于本期')
    detail = (intro + f'{label}净利率不变时，利润为 {money(sales * margin)}；压力情景下，若净利率再降 {(old-margin)*100:.2f} 个百分点，'
              f'利润为 {money(stress)}，{direction}。若收入不再增长，净利率只要继续下降，利润就会回落。')
    threshold = (f'若 {next_period}收入再增 {growth:.2f}%，{label}净利率最多可降 {margin*100-floor:.2f} 个百分点，'
                 f'低于约 {floor:.2f}% 就会少赚。')
    return detail + threshold, threshold + watch


def read(selected, scope, facts, previous, economics, unit, expenses):
    key, label, signal = selected
    profit, revenue = facts[key], facts['revenue']
    refs = revenue.sources + profit.sources
    repeated = False
    history = ''
    prior = previous.get(key)
    if prior and prior.now == profit.before and previous['revenue'].growth > 0 and prior.growth is not None:
        earlier = _signal(previous['revenue'], prior)
        repeated = earlier == signal or (signal == '转亏' and earlier == '不增')
        history = f'上年收入同比 {previous["revenue"].growth:+.2f}%，{label}净利润同比 {prior.growth:+.2f}%。'
        refs += previous['revenue'].sources + prior.sources
    title = {'不增': '增收不增利', '近乎持平': '收入增长，利润近乎持平', '转亏': '收入增长，利润却转亏',
             '落后': '利润仍在增长，但明显慢于收入'}[signal]
    title = ('扣非口径：' if key != 'profit' else '') + ('连续两年' if repeated and signal != '转亏' else '') + title
    now, old = profit.now / revenue.now, profit.before / revenue.before
    extra = (profit.now - profit.before) / (revenue.now - revenue.before) * 100
    summary = f'收入同比 {revenue.growth:+.2f}%，{label}净利润同比 {profit.growth:+.2f}%。'
    if signal == '落后':
        summary += f'利润增速落后收入 {revenue.growth - profit.growth:.2f} 个百分点。'
    breakdown = (f'每多 100 元收入，{label}净利润变动 {extra:+.2f} 元。{label}净利率从 {old*100:.2f}% 降至 {now*100:.2f}%。'
                 f'若净利率维持上期水平，本期会比实际多赚 {money(revenue.now * old - profit.now)}。')
    reason, watch, evidence = _mechanism(facts, economics, unit, expenses, refs)
    other_key, other_label = ('profit', '归母') if key != 'profit' else ('deducted_profit', '扣非归母')
    other = facts.get(other_key)
    if other and other.before is not None:
        refs.extend(other.sources)
        evidence += f'{other_label}净利润从 {money(other.before)} 变为 {money(other.now)}。'
        if key == 'profit' and other.growth is not None and other.growth >= revenue.growth:
            reason = f'扣非增长 {other.growth:.2f}%，快于或跟上收入，先查非经常性损益，不能认定主业议价走弱。'
            watch = '若扣非净利率仍能守住，主业恶化的解释就站不住。'
        elif key != 'profit' and other.now > other.before:
            summary += f'归母增长，但扣非只剩 {money(profit.now)}。' if profit.now > 0 else f'归母增长，但扣非为 {money(profit.now)}。'
    cash = facts.get('cashflow')
    if cash and cash.before is not None:
        refs.extend(cash.sources)
        evidence += f'经营现金从 {money(cash.before)} 变为 {money(cash.now)}。'
        if cash.now < cash.before and profit.now <= profit.before:
            evidence += '现金也在走弱，若应收或库存周转再放慢，利润修复还要过回款这一关。'
    scenario, next_check = _scenario(scope, revenue, profit, label, watch)
    pricing = Lens('pricing', '收入涨了，钱为什么没留下？', history + summary + breakdown + evidence + reason,
                   '增量比值不是新订单利润率。产品结构、成本和费用都会改变结果，单靠净利率不能证明议价能力下降。',
                   refs, title, summary + reason, next_check)
    outlook = Lens('outlook', '再多卖一些，能保住利润吗？', scenario,
                   '这是同口径压力测试，不是业绩预测。若市场原本预期更差，利润走弱也未必带来股价下跌。',
                   revenue.sources + profit.sources)
    return pricing, outlook
