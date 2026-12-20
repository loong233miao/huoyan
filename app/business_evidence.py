"""Cross-check a business against operating peers, linked sectors and matched statement detail."""

import math
import re
from datetime import datetime
from statistics import median
from urllib.parse import urlencode

from app.market import CHINA, MarketUnavailable, payload
from app.market_facts import BASE, END


LINKS = (
    ('农化制品', '化学原料 煤炭开采 油气开采Ⅱ', '种植业 农业综合Ⅱ', '原料与能源成本、农产品价格、出口限制和海外新增供给'),
    ('通信设备 计算机设备', '半导体 元件 光学光电子', '通信服务 IT服务Ⅱ', '器件良率、设备交付、运营商和算力客户资本开支'),
    ('半导体 元件 光学光电子 消费电子 军工电子Ⅱ 其他电子Ⅱ', '电子化学品Ⅱ 专用设备', '通信设备 计算机设备 乘用车', '材料与设备成本、下游去库存和产品代际切换'),
    ('电池 光伏设备 风电设备 电网设备 电机Ⅱ 其他电源设备Ⅱ', '能源金属 工业金属 其他电子Ⅱ', '电力 乘用车', '关键金属价格、组件报价和装机或交付进度'),
    ('乘用车 商用车 摩托车及其他', '汽车零部件 电池 普钢', '汽车服务', '经销商库存、终端折扣和电池成本'),
    ('汽车零部件 家电零部件Ⅱ', '橡胶 工业金属 塑料', '乘用车 商用车 白色家电', '配套份额、年降条款和客户排产'),
    ('化学原料 化学制品 化学纤维 炼化及贸易 塑料 橡胶 电子化学品Ⅱ', '油气开采Ⅱ 煤炭开采', '包装印刷 汽车零部件 纺织制造', '油煤成本、加工价差和下游开工'),
    ('普钢 特钢Ⅱ 工业金属 金属新材料', '冶钢原料 焦炭Ⅱ 煤炭开采', '房屋建设Ⅱ 乘用车 通用设备', '矿价、能源消耗和终端用量'),
    ('房屋建设Ⅱ 基础建设 专业工程 装修装饰Ⅱ 工程咨询服务Ⅱ', '普钢 水泥 工程机械', '房地产开发 铁路公路', '材料采购、业主资金和结算回款'),
    ('房地产开发 房地产服务', '房屋建设Ⅱ 装修建材', '家居用品 白色家电', '施工、交付与入住后消费的时差'),
    ('水泥 装修建材 玻璃玻纤', '煤炭开采 燃气Ⅱ', '房屋建设Ⅱ 房地产开发', '能源价格、新开工与竣工节奏'),
    ('通用设备 专用设备 工程机械 自动化设备', '普钢 特钢Ⅱ 电机Ⅱ', '基础建设 乘用车 半导体', '设备订单、客户扩产与验收周期'),
    ('白酒Ⅱ 非白酒 食品加工 休闲食品 饮料乳品 调味发酵品Ⅱ', '农产品加工 包装印刷', '一般零售 酒店餐饮', '渠道库存、原料与终端动销'),
    ('养殖业 渔业', '饲料 动物保健Ⅱ', '食品加工 酒店餐饮', '饲料成本、出栏量与终端需求'),
    ('种植业 农业综合Ⅱ 农产品加工', '农化制品', '饲料 食品加工', '农资投入、气候、收成和农产品价格'),
    ('煤炭开采 油气开采Ⅱ', '油服工程 专用设备', '电力 炼化及贸易 化学原料', '开采成本、商品价格和长协占比'),
    ('电力 燃气Ⅱ', '煤炭开采 油气开采Ⅱ 电网设备', '普钢 化学原料', '燃料价格、用能需求和结算机制'),
    ('化学制药 生物制品 中药Ⅱ 医疗器械', '化学原料 专用设备', '医药商业 医疗服务', '采购成本、集采、终端使用与回款'),
    ('白色家电 小家电 厨卫电器 黑色家电 其他家电Ⅱ', '家电零部件Ⅱ 工业金属', '一般零售 互联网电商', '材料成本、终端促销与渠道去库存'),
    ('软件开发 IT服务Ⅱ 游戏Ⅱ 数字媒体', '计算机设备 通信服务', '互联网电商 广告营销', '算力成本、续费和广告预算'),
)


def signature(row):
    revenue = row['ttm']['revenue']
    if not row['industrial'] or not revenue or revenue <= 0:
        return None
    measures = [row['ttm'][key] for key in ('capex', 'cash', 'core')]
    if None in measures or measures[0] < 0:
        return None
    return [value / revenue * 100 for value in measures]


def comparisons(row, rows):
    others = [item for item in rows if item['code'] != row['code'] and item['yoy']['revenue'] is not None]
    own = signature(row)
    similar = []
    if own:
        for item in others:
            if item['industry'] != row['industry'] or not (values := signature(item)):
                continue
            distances = [abs(left - right) for left, right in zip(own, values)]
            if max(distances) <= 10:
                similar.append(dict(code=item['code'], name=item['name'], period=item['period'], ratios=values,
                                    rate=item['yoy']['revenue'], distance=sum(distances)))
    similar.sort(key=lambda item: (item['distance'], item['code']))
    near = similar[:8]
    groups = []
    drivers = None
    for sectors, inputs, outputs, factors in LINKS:
        if row['industry'] not in sectors.split():
            continue
        drivers = factors
        for side, industries in [('上游', inputs), ('下游', outputs)]:
            for industry in industries.split():
                peers = sorted((item for item in others if item['industry'] == industry), key=lambda item: item['yoy']['revenue'])
                rates = [item['yoy']['revenue'] for item in peers]
                if len(rates) < 3:
                    continue
                midpoint = median(rates)
                sample = min(peers, key=lambda item: (abs(item['yoy']['revenue'] - midpoint), item['code']))
                groups.append(dict(side=side, industry=industry, count=len(peers), median=midpoint,
                                   growing=sum(value > 0 for value in rates), sample={key: sample[key] for key in ('code', 'name', 'period')}))
        break
    return dict(ratios=own, near=near, total=len(similar), drivers=drivers, groups=groups,
                median=median(item['rate'] for item in near) if len(near) >= 3 else None)


DETAILS = {
    'INCOME': {'revenue': 'TOTAL_OPERATE_INCOME', 'profit': 'PARENT_NETPROFIT', 'cost': 'OPERATE_COST',
               'selling': 'SALE_EXPENSE', 'admin': 'MANAGE_EXPENSE', 'finance': 'FINANCE_EXPENSE'},
    'CASHFLOW': {'cash': 'NETCASH_OPERATE', 'collected': 'SALES_SERVICES'},
    'BALANCE': {'inventory': 'INVENTORY', 'receivables': 'ACCOUNTS_RECE', 'payable': 'ACCOUNTS_PAYABLE',
                'assets': 'TOTAL_ASSETS', 'debt': 'TOTAL_LIABILITIES', 'equity': 'TOTAL_EQUITY',
                'funds': 'MONETARYFUNDS', 'fixed': 'FIXED_ASSET', 'short': 'SHORT_LOAN'},
}


def detailed_statements(docs):
    anchor = docs[0]
    code = anchor['code']
    wanted = {f"{item['year']}-{END[item['kind']]}": item for item in docs}
    matches = {day: {} for day in wanted}
    notices = {day: {} for day in wanted}
    today = datetime.now(CHINA).date().isoformat()
    for table, fields in DETAILS.items():
        columns = ['SECURITY_CODE', 'ORG_CODE', 'REPORT_DATE', 'NOTICE_DATE', 'INDUSTRY_NAME', *fields.values()]
        params = dict(reportName=f'RPT_DMSK_FN_{table}', columns=','.join(columns), sortColumns='REPORT_DATE',
                      sortTypes='-1', pageSize=20, pageNumber=1, source='WEB', client='WEB',
                      filter=f'''(SECURITY_CODE="{code}")(REPORT_DATE>='{min(wanted)}')(REPORT_DATE<='{max(wanted)}')''')
        result = payload(BASE + urlencode(params)).get('result') or {}
        rows = result.get('data')
        if not isinstance(rows, list) or not rows or len(rows) != result.get('count'):
            raise MarketUnavailable('明细表分页或范围未确认。')
        for row in rows:
            day = str(row.get('REPORT_DATE'))[:10]
            if day not in wanted:
                continue
            source = wanted[day]
            notice = str(row.get('NOTICE_DATE'))[:10]
            if (row.get('SECURITY_CODE') != code or str(row.get('ORG_CODE')) != source['org'] or
                    row.get('INDUSTRY_NAME') != source['industry'] or table in notices[day] or
                    not re.fullmatch(r'20\d\d-\d\d-\d\d', notice) or not source['date'] <= notice <= today):
                raise MarketUnavailable('明细主体、行业或公告版本未确认。')
            notices[day][table] = notice
            for key, field in fields.items():
                value = row.get(field)
                if value is not None and (type(value) not in (int, float) or not math.isfinite(value) or abs(value) > 1e18):
                    raise MarketUnavailable('明细金额格式异常。')
                if key in source and source[key] != value:
                    raise MarketUnavailable('明细与三表快照存在差异，请先核对更新版本。')
                matches[day][key] = value
    if any(len(group) != 3 for group in notices.values()):
        raise MarketUnavailable('缺少同口径三表明细。')
    return [dict(matches[day], day=day, notices=notices[day], url=wanted[day]['url']) for day in sorted(wanted, reverse=True)]


def forensic_tests(now, old):
    results = []

    def add(label, value, note, warning):
        results.append(dict(label=label, value=round(value, 2), note=note, warning=warning))

    if None not in (now['assets'], now['equity'], now['debt']):
        residual = now['assets'] - now['equity'] - now['debt']
        add('资产减负债及权益', residual, '差额超过 1 元时先核对合并范围和数据版本。', abs(residual) > 1)
    if None not in (now['short'], now['funds']):
        add('货币资金减短期借款', now['funds'] - now['short'], '再查受限资金、一年内到期债务及存贷利差。', now['funds'] < now['short'])
    if not old or min(now['revenue'], old['revenue']) <= 0:
        return results
    scale = now['revenue'] / old['revenue']
    for key, label, check in [('collected', '销售收现', '收现可能含税、预收和旧款，查账龄与票据。'),
                              ('cost', '营业成本', '区分原料、售价和业务组合。'),
                              ('selling', '销售费用', '查返利政策和费用跨期。'),
                              ('admin', '管理费用', '核实一次性费用与资本化。')]:
        if None not in (now[key], old[key]):
            delta = now[key] - old[key] * scale
            add(f'{label}相对上年收入占比的差额', delta, check, delta < 0 if key == 'collected' else delta > 0)
    if None not in (now['payable'], old['payable'], now['cost'], old['cost'], now['cash']) and old['cost'] > 0 and now['cost'] > 0:
        excess = now['payable'] - old['payable'] * now['cost'] / old['cost']
        if excess > 0:
            balance = now['cash'] - excess
            add('假设结清超出成本增幅的应付后经营现金', balance, '期末应付与累计成本同比配比，仅作压力测试，不能认定延付。', balance < 0)
    if None not in (now['fixed'], old['fixed']) and old['fixed'] > 0:
        delta = now['fixed'] - old['fixed'] * scale
        add('固定资产相对收入等速变化的差额', delta, '核对转固、折旧与产能爬坡，不把账面增加当达产。', delta > 0)
    return results


def forensic_review(catalog, code, period):
    from app.product_review import filing_context

    docs = filing_context(catalog, code, period)
    anchor = docs[max(docs)]
    result = dict(document=anchor['document_id'], code=code, requested=period, rows=[], tests=[])
    if not anchor['industry'] or re.search('银行|保险|证券|金融|信托|期货', anchor['industry']):
        return result | dict(status='excluded')
    prior = docs.get(max(docs) - 4)
    same = prior and prior['industry'] == anchor['industry'] and prior['date'] <= anchor['date']
    rows = detailed_statements([anchor, prior] if same else [anchor])
    return result | dict(status='matched', rows=rows, tests=forensic_tests(rows[0], rows[1] if same else None))
