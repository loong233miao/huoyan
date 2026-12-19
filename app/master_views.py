"""Local applications of public investing methods, not attributed statements."""

from decimal import Decimal

from app.narrative import money


def _sources(*pairs):
    pages = {(source['report_id'], source['page']): {key: source[key] for key in ('report_id', 'page', 'evidence_id')}
             for pair in pairs for source in pair.sources}
    return list(pages.values())


def _view(name, focus, title, detail, check, *pairs):
    return dict(name=name, focus=focus, title=title, detail=detail, check=check, sources=_sources(*pairs))


def _owner(facts):
    cash, capex, revenue = facts.get('cashflow'), facts.get('capex'), facts['revenue']
    if not cash:
        return None
    if capex and capex.now >= 0:
        left = cash.now - capex.now
        title = '经营现金够付购建支出' if left >= 0 else '购建支出超过了经营现金'
        return _view('巴菲特', '再投资', title,
                     f'经营现金流净额 {money(cash.now)}，减去购建长期资产支付的 {money(capex.now)}，余量为 {money(left)}。',
                     '把扩产和维持经营的投入分开。若扩产后回款增加，短期缺口未必是坏事；若靠推迟更新设备留下现金，余量也不能当成可分红金额。',
                     cash, capex)
    if revenue.now > 0:
        detail = f'每 100 元收入对应经营现金流净额 {cash.now * 100 / revenue.now:.2f} 元。'
        if cash.before is not None:
            detail += f'上年同期为 {cash.before * 100 / revenue.before:.2f} 元。'
        return _view('巴菲特', '现金创造', '经营现金为正，仍要扣除必要投入' if cash.now > 0 else '经营活动没有留下净现金',
                     detail, '未核实购建支出，不能算股东可取走多少钱。若回款依靠预收或延付，先看下一期是否逆转。', cash, revenue)


def _growth(facts):
    revenue, inventory = facts['revenue'], facts.get('inventory')
    if inventory and inventory.now >= 0 and inventory.growth is not None:
        gap = inventory.growth - revenue.growth
        title = '存货增速没有超过收入'
        if gap > 0:
            title = '存货增速高于收入' if inventory.growth > 0 else '收入下滑，存货降幅更小'
        return _view('彼得·林奇', '增长验证', title,
                     f'全年收入同比 {revenue.growth:+.2f}%，期末存货账面价值同比 {inventory.growth:+.2f}%，相差 {abs(gap):.2f} 个百分点。',
                     '把在手订单和下一期发货对上。若交付加速、库存回落，可能是备货；若跌价准备增加，增长故事就要打折。', revenue, inventory)
    profit = facts.get('profit')
    if profit and profit.before is not None:
        rising = profit.now > profit.before
        title = ('增收也增利' if rising else '收入增加，归母利润没有增加') if revenue.growth > 0 else (
            '归母利润改善，并非收入扩张' if rising else '收入与归母利润都未增长')
        return _view('彼得·林奇', '增长验证', title,
                     f'收入同比 {revenue.growth:+.2f}%，归母净利润从 {money(profit.before)} 变为 {money(profit.now)}。',
                     '拆开销量、售价和低基数。若下期销量和扣非利润不跟随，不能把这次变化当成长趋势。', revenue, profit)


def _inversion(facts, checks):
    bridge = checks.get('profit_bridge')
    if bridge:
        return _view('查理·芒格', '逆向排除', bridge.summary.rstrip('。'), bridge.detail,
                     bridge.limit, facts['profit'], facts['deducted_profit'])
    test = checks.get('cash_test')
    if test:
        return _view('查理·芒格', '逆向排除', test.summary.rstrip('。'), test.detail, test.limit, test)


def _business(facts, economics):
    if not economics:
        return None
    revenue = facts['revenue']
    _, effect, question = economics
    change = effect * 100 / revenue.now
    title = '每元收入留下的毛利变多了' if change > 0 else '每元收入留下的毛利变少了' if change < 0 else '毛利率持平，仍要看销量'
    detail = f'毛利率同比变化 {change:+.2f} 个百分点。按本期收入不变测算，这一变化对应毛利额变动 {money(effect)}。'
    return dict(name='段永平', focus='生意模式', title=title, detail=detail, sources=question['sources'],
                check='先查同一产品的售价、销量和单位成本。若只是原料降价或产品结构改变，不能据此认定有定价权。')


def _defence(facts):
    core, revenue = facts.get('deducted_profit'), facts['revenue']
    if not core or core.before is None or revenue.now <= 0:
        return None
    margin = core.now * 100 / revenue.now
    old = core.before * 100 / revenue.before
    title = '扣非后没有正利润' if margin <= 0 else '扣非盈利缓冲变薄' if margin < old else '扣非盈利仍有缓冲'
    return _view('本杰明·格雷厄姆', '盈利缓冲', title,
                 f'每 100 元营业收入留下的扣非归母利润，从 {old:.2f} 元变为 {margin:.2f} 元。',
                 '若客户违约或存货减值，扣非盈利还能否覆盖损失？这只是经营缓冲，缺少价格和资产折价核验，不能判断估值安全边际。',
                 core, revenue)


def _downside(facts):
    cash, capex = facts.get('cashflow'), facts.get('capex')
    if not cash or not capex or capex.now < 0 or not cash.now:
        return None
    stressed = cash.now - abs(cash.now) * Decimal('0.2') - capex.now
    condition = '经营现金净流入减少' if cash.now > 0 else '经营现金净流出增加'
    title = '压力情景下仍可覆盖购建' if stressed >= 0 else '压力情景下出现现金缺口' if cash.now >= capex.now else '现金缺口可能进一步扩大'
    return _view('霍华德·马克斯', '下行风险', title,
                 f'假设{condition} 20%，购建支出仍为 {money(capex.now)}，扣除后的余量将从 {money(cash.now - capex.now)} 变为 {money(stressed)}。',
                 '20% 是假设，不是预测。若扩产可以推迟，压力会减轻；若短债同时到期，还要查可动用现金和再融资安排。', cash, capex)


def perspectives(facts, checks, economics, tests=()):
    views = [_owner(facts), _growth(facts), _inversion(facts, {item.key: item for item in checks}),
             _business(facts, economics), _defence(facts), _downside(facts)]
    tests_by_key = {item.key: item for item in tests}
    roles = [('funding_test', 'conversion_test', 'cash_bridge_test'), ('earnings_test', 'margin_test'),
             ('cash_bridge_test', 'earnings_test'), ('margin_test',), ('earnings_test',), ('funding_test',)]
    result = []
    for view, keys in zip(views, roles):
        if not view:
            continue
        test = next((tests_by_key[key] for key in keys if key in tests_by_key), None)
        if test:
            view['test'] = test.key
            if view['focus'] == '逆向排除' and test.key == 'cash_bridge_test':
                view['title'] = test.finding
                view['detail'] = test.alternative
                view['check'] = test.reversal
                view['sources'] = _sources(test)
            elif view['focus'] == '盈利缓冲':
                view['check'] = test.reversal.split('。')[0] + '。这不是估值安全边际，仍缺价格和资产折价核验。'
            elif view['focus'] == '生意模式':
                view['check'] = test.alternative + view['check']
                view['sources'] = _sources(test)
        result.append(view)
    return result


def contrast(facts):
    cash, capex, core = (facts.get(key) for key in ('cashflow', 'capex', 'deducted_profit'))
    if not cash or not capex or capex.now < 0 or not core or core.before is None:
        return ''
    if core.now > core.before and cash.now < capex.now:
        return '扣非利润增加，但经营现金还不够付购建支出。先核对新增项目何时投产、何时收到货款。'
    if core.now <= core.before and cash.now > capex.now:
        return '购建后还有现金，扣非利润却没增加。先分清现金来自回款改善，还是减少了投入。'
    if cash.now >= capex.now and cash.now * Decimal('0.8') < capex.now:
        return '本期经营现金能覆盖购建，但若净流入减少 20% 就会出现缺口。先核对哪些支出可以推迟。'
    return ''
