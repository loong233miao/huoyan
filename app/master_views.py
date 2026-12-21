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


def _cite(view, sources):
    refs = {(ref['report_id'], ref['page']): {key: ref[key] for key in ('report_id', 'page', 'evidence_id')}
            for ref in view['sources'] + sources}
    view['sources'] = list(refs.values())


def _owner_case(view, facts, bridge, tests):
    cash, capex = facts['cashflow'], facts.get('capex')
    if not capex or capex.now < 0:
        view['challenge'] = '经营现金还没扣掉维持现有产能的支出。缺这一步，不能把账面盈利当作股东可以拿走的钱。'
        if 'conversion_test' in tests:
            view['challenge'] = tests['conversion_test'].evidence + view['challenge']
            _cite(view, tests['conversion_test'].sources)
        return
    left = cash.now - capex.now
    if cash.before is not None and capex.before is not None and capex.before >= 0:
        old = cash.before - capex.before
        view['detail'] += f'上期同口径余量 {money(old)}，本期变化 {money(left-old)}。'
    if bridge and None not in bridge[0]['payables']:
        current, prior = bridge[0]['payables']
        normalized = left - (current - prior)
        view['challenge'] = (f'若经营性应付对现金的贡献与上年相同，购建后余量为 {money(normalized)}。'
                             '这项调节涵盖多类经营性应付，不只供应商货款。')
        view['title'] = ('不靠应付多贡献现金，也能负担本期购建' if normalized >= 0 and left >= 0 else
                         '应付贡献回到上年，购建就有缺口' if left >= 0 else
                         '应付贡献回到上年，购建缺口可以消除' if normalized >= 0 else '换回上年应付贡献，仍不够支付购建')
        view['check'] = ('若下期购建后的余量只靠压缩支出维持，就不能认定现金创造能力增强。'
                         '尚未区分维护和扩产，余量不等于股东收益。')
        _cite(view, bridge[1])
    elif 'funding_test' in tests:
        view['challenge'] = tests['funding_test'].alternative
        _cite(view, tests['funding_test'].sources)
    else:
        view['challenge'] = '维持性投入和扩张投入未分开。对前者持续少付，会高估可分配现金；后者增加则可能暂时压低余量。'


def _growth_case(view, facts, review, tests):
    customer = review.get('customer_exposure')
    collection = review.get('collection_test')
    if collection:
        view['detail'] += collection['detail'].split('。')[0] + '。'
        _cite(view, collection['sources'])
    if customer:
        view['challenge'] = customer['detail'] + customer['alternative']
        _cite(view, customer['sources'])
        view['check'] = ('若新增销售集中在原有大客户，且销售收现占比下降，就要下调对增长持续性的判断。'
                         '反之，其他客户增量足以补缺且回款跟上，集中风险才有所缓解。前五名未必是同一批客户。')
    elif collection:
        view['challenge'] = collection['finding'] + '。' + collection['alternative']
    elif 'earnings_test' in tests:
        view['challenge'] = tests['earnings_test'].evidence
        _cite(view, tests['earnings_test'].sources)
    else:
        view['challenge'] = '报表收入按确认口径计量，并不等于终端卖出。缺少订单和交付对照时，不判断需求是否持续。'
    inventory = facts.get('inventory')
    if collection and inventory and inventory.growth is not None and inventory.now >= 0:
        faster = inventory.growth > facts['revenue'].growth
        better = Decimal(collection['extra']) > 0
        view['title'] = ('库存跑得快，但销售收现占比改善' if faster and better else
                         '库存快于收入，销售收现占比也没改善' if faster else
                         '库存没跑赢收入，收现占比也在提高' if better else '存货未跑赢收入，收现占比却未提高')


def _inversion_case(view, facts, review, tests):
    collection = review.get('collection_test')
    cash = facts.get('cashflow')
    if collection and cash and cash.before is not None:
        adjusted = Decimal(collection['adjusted'])
        view['challenge'] = collection['alternative'] + '这是直接法，和应付调节解释同一笔现金，不能重复扣减。'
        _cite(view, collection['sources'])
        if cash.now > cash.before:
            view['title'] = ('拿掉收现比例改善，经营现金依然增长' if adjusted > cash.before else
                             '拿掉收现比例改善，经营现金增长就消失了')
        else:
            view['title'] = ('收现比例恢复后，经营现金可以转为增长' if adjusted > cash.before else
                             '换回上期收现比例也无法扭转现金走势')
        view['check'] = '若应收账龄拉长，或本期多收主要来自预收与旧款，不能把收现占比上升当成客户付款变快。'
    elif 'earnings_test' in tests:
        view['challenge'] = tests['earnings_test'].alternative
        _cite(view, tests['earnings_test'].sources)
    else:
        view['challenge'] = '经营净现金同时受收款和付款影响。缺少两期直接法明细，无法排除付款节奏改变这一解释。'


def _business_case(view, economics, review, unit_margin):
    scale, effect, _ = economics
    view['detail'] += f'按上期毛利率算，收入规模变化对应的毛利变动为 {money(scale)}，两项合计 {money(scale+effect)}。'
    customer = review.get('customer_exposure')
    if unit_margin:
        view['challenge'] = unit_margin['detail'] + unit_margin['limit']
        _cite(view, unit_margin['sources'])
    elif customer:
        view['challenge'] = customer['detail'] + '客户集中可能带来规模效应，也可能把议价权交给买方。单凭合并毛利率，分不开售价、产品组合和成本变化。'
        _cite(view, customer['sources'])
    else:
        view['challenge'] = '若高毛利产品占比上升，即使每款产品都没有提价，总毛利率也能提高。缺少同品量价成本对照，不认定定价权。'
    if effect > 0:
        view['title'] = '毛利改善更靠规模，不足以证明提价' if scale > effect else '毛利率抬升，仍需排除产品结构变化'
    elif effect < 0:
        view['title'] = '规模扩张抵消了毛利率下滑' if scale + effect > 0 else '毛利率下滑，规模变化没能补足'


def _defence_case(view, facts):
    core = facts['deducted_profit']
    balances = [facts.get(key) for key in ('receivables', 'inventory')]
    if all(pair and pair.now >= 0 for pair in balances) and sum(pair.now for pair in balances) > 0:
        exposed = sum(pair.now for pair in balances)
        hit = exposed * Decimal('0.05')
        view['challenge'] = (f'应收账款和存货账面价值合计 {money(exposed)}。若对两者额外计提 5%，税前影响为 {money(hit)}。'
                             '这是损失规模假设，不是坏账概率，也不能直接从税后扣非归母利润中扣除。')
        _cite(view, balances[0].sources + balances[1].sources)
    elif core.now > 0:
        floor = core.before / core.now * facts['revenue'].now
        view['challenge'] = (f'保持本期扣非净利率，收入需达到 {money(floor)} 才能保住上期扣非利润。'
                             '需求下降时固定费用难以等比例下降，这个门槛可能偏低。' if core.before > 0 else
                             '上期没有正的扣非利润，不能用低基数增幅判断安全边际。')
    else:
        view['challenge'] = f'仅回到扣非盈亏平衡就需弥补 {money(-core.now)}，不以负利润倒推估值。'


def _downside_case(view, facts, direct):
    cash, spend = facts['cashflow'], facts['capex']
    left = cash.now - spend.now
    if direct and direct[0]['collections'][0] > 0:
        receipts = direct[0]['collections'][0]
        threshold = abs(left) / receipts * 100
        view['challenge'] = (f'换成收款延期情景：销售收现为 {money(receipts)}，其他收支和购建额不变。'
                             + (f'若超过约 {threshold:.2f}% 的销售收现推迟到下期，购建后就会有缺口。' if 0 <= left < receipts else
                                '即使本期销售收现全部推迟，其他现金来源仍可覆盖购建。' if left >= receipts else
                                f'要填平已有缺口，还需多收相当于本期销售收现 {threshold:.2f}% 的现金。'))
        view['check'] = '20% 为独立假设，不能与延期情景叠加。若项目支出有刚性且融资续接困难，短期缺口才更容易演变为流动性风险。'
        _cite(view, direct[1])
    else:
        view['challenge'] = f'经营现金净额每恶化相当于本期绝对值的 1%，购建后余量就减少 {money(abs(cash.now)/100)}。这不等于现金余额或偿债能力。'


def perspectives(facts, checks, economics, tests=(), *, audit=(), direct=None, bridge=None, unit_margin=None, drivers=()):
    views = [_owner(facts), _growth(facts), _inversion(facts, {item.key: item for item in checks}),
             _business(facts, economics), _defence(facts), _downside(facts)]
    tests_by_key = {item.key: item for item in tests}
    review = {item['id']: item for item in audit}
    evidence = {item['id']: item for item in drivers}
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
        if view['name'] == '巴菲特':
            _owner_case(view, facts, bridge, tests_by_key)
        elif view['name'] == '彼得·林奇':
            _growth_case(view, facts, review, tests_by_key)
        elif view['name'] == '查理·芒格':
            _inversion_case(view, facts, review, tests_by_key)
        elif view['name'] == '段永平':
            _business_case(view, economics, review, unit_margin)
        elif view['name'] == '本杰明·格雷厄姆':
            _defence_case(view, facts)
        else:
            _downside_case(view, facts, direct)
        methods = {'彼得·林奇': ('region_test', 'capital_review'), '查理·芒格': ('physical_test',),
                   '段永平': ('unit_test', 'research_test'), '巴菲特': ('capital_review', 'asset_test', 'research_test'),
                   '霍华德·马克斯': ('depreciation_test', 'asset_test')}
        driver = next((evidence[key] for key in methods.get(view['name'], ()) if key in evidence), None)
        if driver:
            view['driver'] = driver['id']
            _cite(view, driver['sources'])
            if driver['id'] == 'region_test':
                view['check'] = '先核对增长来源地区的后续交付与回款。地区集中和客户集中可能重叠，不能把两次压力测试相加。' + view['check']
            elif driver['id'] == 'physical_test' and driver['conflict']:
                view['check'] = '先用未取整的产销存明细核对差异，再判断备货是否合理。' + view['check']
            elif driver['id'] == 'unit_test':
                view['check'] = '先核对同规格产品的成交价、良率和单位材料成本；均价提高也可能只是产品组合变了。' + view['check']
            elif driver['id'] in ('capital_review', 'asset_test', 'research_test', 'depreciation_test'):
                view['check'] = driver['limit'] + view['check']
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
