"""Evidence-limited tests of competing explanations for quarterly performance."""

import re


MODELS = (
    ('银行', '银行', '生息资产规模 × 净息差，再扣信用成本', '拆出净息差、逾期迁徙和拨备；拨备少提不能证明资产改善。'),
    ('保险', '保险', '承保服务结果与投资收益分开看', '查综合成本率、新业务价值与投资收益；投资浮盈不能证明承保改善。'),
    ('证券|多元金融|信托|期货', '资本市场服务', '交易量 × 费率，加上利差及自营损益', '分开手续费、利息净额与自营收益，核实风险敞口和杠杆。'),
    ('半导体|元件|光学光电子|军工电子|消费电子|其他电子', '电子制造', '出货量 × 单价，良率和产能利用率影响单位成本', '核实客户验证、良率、存货跌价及研发资本化，避免把补库当成终端复苏。'),
    ('通信设备|光通信|光模块', '通信硬件', '分产品代际看出货量、单价与良率', '对照新旧产品占比、客户验收和应收账龄，区分订单增长与提前交付。'),
    ('光伏|电池|风电|电源|电网', '能源装备', '交付量 × 单价，扣材料、质保与产线折旧', '核实单位成本、排产与在建产能；降价快于降本时，扩产可能拖累回报。'),
    ('化学制药|生物制品|中药|医药|医疗|动物保健', '医药与医疗', '分品种销量 × 实际结算价，单列授权和里程碑款', '查集采降价、研发资本化与管线进度；一次性授权不可直接外推。'),
    ('化学|农化|化工|塑料|橡胶|炼化|造纸|水泥|玻璃|金属|钢|煤炭|焦炭|油气', '资源与加工', '销量 × 单位价差，另看库存成本和开工率', '核对产品实现价、原料到厂价和同行新增产能；低价库存耗尽后重算价差。'),
    ('白酒|食品|饮料|调味|家电|服装|个护|化妆|家居|饰品', '品牌与渠道', '终端销量 × 净售价，扣渠道返利和推广费用', '区分经销商进货与终端动销；查批价、返利、合同负债和渠道库存。'),
    ('房地产|建设|工程(?!机械)|装修', '项目开发与履约', '签约、履约、验收、收款分属不同阶段', '核对合同资产、项目结转、受限资金及有息债务，签约不等于收入。'),
    ('游戏|软件|互联网|IT服务|广告|数字媒体|通信服务', '软件与平台', '付费客户数 × 客单价，区分订阅、项目和流量变现', '核实续费、获客成本、递延确认和开发支出，区分新品首发与留存。'),
    ('电力|燃气|公路|港口|机场|物流|环境治理', '基础设施运营', '利用量 × 结算单价，扣可变成本和固定折旧', '区分存量利用率与新增项目，核对调价、特许经营年限与维持性支出。'),
    ('零售|连锁|贸易|酒店|旅游|餐饮', '门店与流通', '经营网点 × 单店销售，分开自营和代理', '查同店增长、周转和租赁成本，核实总额法与净额法是否变化。'),
    ('养殖|农业|农产品|种植|林业|饲料|渔业', '农林牧渔', '出栏或产量 × 售价，减去单位养殖或种植成本', '核对存栏、生物资产、饲料成本和减值；涨价不代表效率提高。'),
    ('设备|制造|机械|装备|汽车|车|电机|电器|零部件|兵装', '装备制造', '交付量 × 单价，产线利用率决定固定成本摊薄', '对照新增订单、产销率、转固和折旧，区分消耗旧单与需求扩张。'),
)


def model_for(industry):
    for pattern, label, driver, check in MODELS:
        if re.search(pattern, industry or ''):
            return dict(label=label, driver=driver, check=check)
    return dict(label='分部核查', driver='按业务拆分收入、成本与投入，不预设单一盈利模式',
                check='先核对分部收入占比、内部抵销与客户集中度，不能把行业分类当作主营业务。')


def amount(value):
    if abs(value) >= 1e8:
        return f'{value / 1e8:,.2f} 亿元'
    if abs(value) >= 1e4:
        return f'{value / 1e4:,.2f} 万元'
    return f'{value:,.2f} 元'


def quarter_checks(now, base, industrial):
    results = []

    def add(key, label, value, prior):
        if value is not None and prior is not None:
            results.append(dict(key=key, label=label, change=round(value - prior, 2), current=value, base=prior))

    add('revenue', '营业总收入', now['revenue'], base['revenue'])
    add('core', '扣非归母', now['core'], base['core'])
    if industrial:
        add('cash', '经营现金净额', now['cash'], base['cash'])
    return results


def thesis(checks):
    values = {item['key']: item['change'] for item in checks}
    if not {'revenue', 'core'} <= values.keys():
        return '缺少单季营收或扣非同期数，不判断增长持续性。'
    if values['revenue'] <= 0:
        return '收入未增长，扣非改善不能归因于规模扩张。' if values['core'] > 0 else '收入与扣非均未增长，尚无同步复苏证据。'
    if values['core'] <= 0:
        return '收入增长没有带动扣非利润，先核实价格、产品结构与成本。'
    if 'cash' not in values:
        return '收入与扣非同步增加；仅凭这两项不能证明增长可持续。'
    if values['cash'] <= 0:
        return '收入与扣非增加，但经营现金没有同步改善，先查收付款节奏。'
    return '收入、扣非与经营现金同步增加。仍须排除预收增加或延付供应商。'


def perspectives(row, history):
    views = []
    now, base = row['quarter'], row['base']
    recent = [item.get('quarter') or {} for item in history[:8]]
    if len(recent) == 8 and all(item.get('revenue') is not None and item['revenue'] > 0 for item in recent):
        rates = [(recent[offset]['revenue'] / recent[offset + 4]['revenue'] - 1) * 100 for offset in range(4)]
        growing = sum(rate > 0 for rate in rates)
        views.append(dict(name='彼得·林奇', title='增长是持续的，还是只发生在一个季度？',
                          finding=f'近四季有 {growing} 季收入同比增长，从早到晚为 ' + '、'.join(f'{rate:+.2f}%' for rate in reversed(rates)) + '。',
                          challenge='四季均增长，下一步排除并表和提价，不能直接当成销量增长。' if growing == 4 else '季度表现并不支持持续增长，先拆上年基数与订单交付时点。'))
    if row['industrial'] and min(now['revenue'] or 0, base['revenue'] or 0) > 0 and None not in (now['core'], base['core']):
        margin = now['core'] / now['revenue'] * 100
        old = base['core'] / base['revenue'] * 100
        delta = now['core'] - now['revenue'] * old / 100
        views.append(dict(name='段永平', title='规模扩大后，每一元收入更赚钱吗？',
                          finding=f'单季扣非净利率从 {old:.2f}% 到 {margin:.2f}%。只保留原净利率，本季扣非利润与实际相差 {amount(abs(delta))}。',
                          challenge='利润率改善还需排除原料降价、税率变化和费用递延；核对同款产品售价与销量。' if delta > 0 else '扣非利润率没有上升。若是新品投入，后续销售应足以覆盖新增费用，不能只看收入。'))
    if row['industrial'] and len(recent) >= 4 and all(item.get('cash') is not None and item.get('capex') is not None and item['capex'] >= 0 for item in recent[:4]):
        residuals = [item['cash'] - item['capex'] for item in recent[:4]]
        largest = max(residuals)
        remaining = sum(residuals) - largest
        if largest > 0:
            views.append(dict(name='查理·芒格', title='去掉最好的一季，还能覆盖购建投入吗？',
                              finding=f'购建后现金最强的是 {history[residuals.index(largest)]["period"]}，贡献 {amount(largest)}。剔除后，其余三季合计 {amount(remaining)}。',
                              challenge='余量依赖单季。核对期末集中收款、供应商付款与季节性，不能简单年化。' if remaining < 0 else '其余三季合计仍可覆盖，但还要看维持性支出是否被推迟。'))
    return views


def review(row, history):
    current = history[0]
    previous = history[4] if len(history) > 4 and not history[4].get('missing') else None
    model = model_for(row['industry'])
    now, base = row['quarter'], row['base']
    checks = quarter_checks(now, base, row['industrial'])
    pro, con, unknown = [], [], []
    for item in checks:
        delta = item['change']
        direction = '增加' if delta > 0 else '减少' if delta < 0 else '持平'
        text = f"{item['label']}同比{direction}" + (f' {amount(abs(delta))}' if delta else '')
        if item['current'] <= 0 and delta > 0:
            text += '，但仍非正'
        (pro if delta > 0 else con).append(text)
    if len(checks) < (3 if row['industrial'] else 2):
        unknown.append('缺本季或上年同季可比金额，未计入相应检验。')
    gap = row['peers']['revenue']['gap']
    if gap is not None:
        (pro if gap > 0 else con).append(f'营收增速相对同行中位数 {gap:+.2f} 个百分点')
    else:
        unknown.append('缺正数基期或同行样本不足，无法剥离行业影响。')
    risks = []
    if None not in (now['core'], now['profit'], base['core'], base['profit']):
        change = now['profit'] - base['profit']
        core = now['core'] - base['core']
        if change > 0 and core <= 0:
            risks.append(dict(title='利润增长依赖非经常性差额',
                              detail=f'归母增量 {amount(change)}，扣非增量 {amount(core)}，差额 {amount(change - core)}。',
                              check='对照非经常性损益明细，剔除补贴、处置与估值变动后再看增量。'))
    if row['industrial']:
        for key, label in (('receivables', '应收账款'), ('inventory', '存货')):
            if key not in row['flags'] or not previous or not current or previous[key] is None or previous[key] <= 0:
                continue
            tied = current[key] - previous[key] * (1 + row['rates']['revenue'] / 100)
            if tied <= 0 or current['cumulative']['revenue'] <= 0:
                continue
            risks.append(dict(title=f'{label}增长超过收入',
                              detail=f"若与累计营收同步增长，期末{label}应少 {amount(tied)}。这不是已确认损失。",
                              check='查期后收款与长账龄占比，排除信用期延长。' if key == 'receivables' else '查产成品、原料及跌价准备，区分备货与滞销。'))
        if 'cash' in row['flags']:
            risks.append(dict(title='盈利未转为正经营现金', detail=f"近四季归母 {amount(row['ttm']['profit'])}，经营现金 {amount(row['ttm']['cash'])}。",
                              check='比对营运资金、非现金收益及少数股东损益，不能直接把差额当作坏账。'))
    conclusion = thesis(checks)
    if risks:
        conclusion += '优先核实：' + '、'.join(item['title'] for item in risks) + '。'
    return dict(model=model, pro=pro, con=con, unknown=unknown, risks=risks, conclusion=conclusion,
                checks=checks, perspectives=perspectives(row, history))
