"""Bounded annual-report evidence with separate dates for plans and outcomes."""

import re
from decimal import Decimal

from app.annual_comparison import AMOUNT, RESTATED, UNITS, Incomparable, annual_pairs, replay
from app.market import MarketUnavailable
from app.note_amounts import note_amounts
from app.operations import compact, public_pages, verified_year
from app.product_review import filing_context


TOPICS = (
    ('收入确认与回款', '合同资产|应收款项融资|应收票据|信用期|保理业务|终止确认的应收|收入确认时点', '回到合同条款、验收时间和期后收款，核对是否提前确认。'),
    ('利润与费用跨期', '研发投入资本化|开发支出资本化|资本化研发|折旧年限|会计估计变更|使用寿命变更|资产处置收益', '将当期新增资本化和折旧估计变动与利润增量比较。'),
    ('资金可用性', '受限货币资金|使用受限的货币资金|受到限制的货币资金|所有权或使用权受到限制|存款利息收入|票据保证金|质押存款', '核实受限部分及存款收益，不将账面余额全部视为可偿债现金。'),
    ('资产减值', '商誉减值|存货跌价准备|在建工程减值|长期股权投资减值|可收回金额|预期信用损失率', '对照资产组、折现率和账龄，查减值测试假设是否变化。'),
    ('关联交易', '关联方资金拆借|关联方应收应付|关联方交易情况|关联采购|关联销售|非经营性资金占用', '核对交易定价、关联方余额和非经营性占用。'),
    ('审计与内控', '关键审计事项|保留意见的基础|无法表示意见|否定意见|与持续经营相关的重大不确定性|改聘会计师|变更会计师|内部控制重大缺陷', '审计关注事项不等于非标意见；需核对意见原文及上期变化。'),
    ('股东与激励', '股权质押|股份质押|质押股份|控股股东质押|业绩承诺完成|业绩补偿|减持计划', '核对主体、比例、履约期限及补偿安排，区分公司与股东义务。'),
    ('现金流与供应商融资', '供应商融资|应收账款保理|票据贴现|已背书或贴现|应收账款转让|应付票据|经营性应付项目的增加', '查有无追索权和结算方式改变，不能仅凭现金增加断定回款改善。'),
    ('外部供需与单耗', '单位产品耗用|单位产品消耗|原料单耗|原料自给率|自有矿|出口配额|海外新增产能|出口政策|原料自给|长协价格', '确认产品、单位、生产范围和时滞。行业描述不能代填公司的实际成本。'),
)
RATIOS = {
    '净息差': '净息差|净利息收益率', '信用成本': '信用成本', '不良贷款率': '不良贷款率',
    '拨备覆盖率': '拨备覆盖率', '核心一级资本充足率': '核心一级资本充足率', '成本收入比': '成本收入比',
    '普通股加权 ROE': '归属于本行普通股股东的加权平均净资产收益率',
}
SCALES = {'万亿元': 10**12, '亿元': 10**8, '万元': 10**4}


def note_leads(pages):
    result = []
    texts = [compact(page) for page in pages]
    for label, pattern, check in TOPICS:
        best = None
        for number, text in enumerate(texts, 1):
            if '目录' in text[:90] or len(text) < 30:
                continue
            for hit in re.finditer(pattern, text):
                excerpt = text[max(0, hit.start()-39):hit.end()+83]
                if re.match(r'^[：:、）)]{0,3}(?:□适用[√☑]不适用|不适用|无[。；])', text[hit.end():]):
                    continue
                score = 3 * bool(re.search(r'\d[\d,.]*[万元%]|\d,\d{3}', excerpt)) + 2 * ('附注' in text[:120])
                score += int('期末' in excerpt or '本期' in excerpt) + int('审计' in label and '审计报告' in text)
                if best is None or score > best[0]:
                    best = score, dict(label=label, key=hit[0], text=excerpt, page=number, check=check)
        if best:
            result.append(best[1])
    return result


def bank_ratios(pages, year):
    found = {}
    for number, page in enumerate(pages[:50], 1):
        for label, pattern in RATIOS.items():
            for match in re.finditer(rf'(?m)^[ \t]*(?:{pattern})(?:[（(]\d+[）)])?[ \t]+(\d{{1,4}}(?:\.\d+)?)%?[ \t]+(\d{{1,4}}(?:\.\d+)?)%?(?=\s|$)', page.replace('％', '%')):
                header = compact(page[:match.start()])[-1000:]
                if not re.search(rf'{year}年.{{0,35}}?{year-1}年', header) or '%' not in header:
                    continue
                now, old = map(float, match.groups())
                if max(now, old) > (5000 if label == '拨备覆盖率' else 100):
                    continue
                key = label
                if label == '核心一级资本充足率':
                    methods = re.findall('高级法|权重法', header[-160:])
                    if methods:
                        key += f'（{methods[-1]}）'
                entry = dict(label=key, current=now, prior=old, delta=round(now-old, 4), page=number)
                if key in found and (not found[key] or (found[key]['current'], found[key]['prior']) != (now, old)):
                    entry = None
                found[key] = entry
    return [entry for entry in found.values() if entry]


def management_plans(pages, year):
    candidates = []
    targets = {}
    for number, page in enumerate(pages[:130], 1):
        for sentence in re.split('[。！？]', compact(page)):
            match = re.search(rf'(?:公司|本集团)?{year+1}年(?:度)?[，,]?(?:本公司|公司|本集团)?(?:工作计划|经营计划|计划|力争|经营目标|预计实现)', sentence)
            if not match or re.search('董事会会议|审计委员会|审计部|议案|股东大会|行业预计|子公司|募投项目', sentence):
                continue
            excerpt = sentence[match.start():match.start()+192]
            if len(excerpt) < 16:
                continue
            category = '附条件' if re.search('如果|假设|若|前提|取决于|条件下', sentence) else '经营目标'
            amounts = list(re.finditer(rf'营业收入(?:达到|实现|为)?(超过|不低于|约|力争达到)?({AMOUNT})(万亿元|亿元|万元)', excerpt))
            entry = dict(page=number, text=excerpt, year=year+1, category=category)
            if len(amounts) == 1 and not re.search(r'板块|分部|业务收入|左右|区间|上下|不超过|同比|预计实现|[~至—-]\d|母公司|分公司|境内|境外|海外|国内|国外|区域|地区|分产品|其中|主营业务|事业部|出口|剔除|不含|美元|港元', sentence):
                hit = amounts[0]
                prefix = excerpt[match.end()-match.start():hit.start()]
                scope = re.fullmatch(r'[：:，,]?(?:公司|本集团)?(?:实现|完成|达到)?(?:新签合同额(?:超过|不低于)?' + AMOUNT + r'(?:万亿元|亿元|万元)[、，,])?(?:合并口径|合并)?', prefix)
                if scope and hit[1] != '约' and category == '经营目标':
                    target = float(Decimal(hit[2].replace(',', '')) * SCALES[hit[3]])
                    if 0 < target < 1e16:
                        entry.update(target=target, strict=hit[1] == '超过')
                        key = (target, entry['strict'])
                        if key in targets:
                            original = targets[key]
                            if number != original['page'] and number not in original.get('other_pages', []):
                                original.setdefault('other_pages', []).append(number)
                            continue
                        targets[key] = entry
            candidates.append(entry)
    return sorted(candidates, key=lambda item: 'target' not in item)[:4]


def reported_sales(pages, year):
    found = {}
    for number, page in enumerate(pages[:30], 1):
        for match in re.finditer(rf'(?m)^[ \t]*营业收入(?:[（(](百万元|万元|千元|元)[）)])?[ \t]+({AMOUNT})[ \t]+{AMOUNT}(?=\s|$)', page):
            header = compact(page[:match.start()])[-800:]
            if not re.search(rf'{year}年{year-1}年', header) or re.search('季度|半年度|母公司利润表|分部信息|分地区|分产品|美元|港元|欧元', header):
                continue
            units = re.findall(r'(?:单位[：:]?|人民币)(百万元|万元|千元|元)', header)
            unit = match[1] or (units[-1] if units else None)
            if unit:
                value = float(Decimal(match[2].replace(',', '')) * UNITS[unit])
                found[value] = dict(value=value, page=number)
    return next(iter(found.values())) if len(found) == 1 else None


def settle_plans(prior, current):
    actual = current.get('sales')
    targets = [item for item in prior['plans'] if 'target' in item]
    if (len(targets) != 1 or not actual or prior['year'] + 1 != current['year'] or
            prior['date'] >= f"{current['year']+1}-01-01" or prior['date'] >= current['date']):
        return
    plan = targets[0]
    if plan['year'] != current['year']:
        return
    met = actual['value'] > plan['target'] if plan['strict'] else actual['value'] >= plan['target']
    plan.update(actual=actual['value'], actual_page=actual['page'], actual_url=current['url'],
                gap=round(actual['value'] - plan['target'], 2), met=met)


def annual_evidence(catalog, code, period):
    docs = filing_context(catalog, code, period)
    anchor = docs[max(docs)]
    selected = [docs[key] for key in sorted(docs, reverse=True) if docs[key]['kind'] == 'annual' and docs[key]['date'] <= anchor['date']][:2]
    industrial = anchor['industry'] and not re.search('银行|保险|证券|金融|信托|期货', anchor['industry'])
    reports = []
    for filing in selected:
        report = dict(year=filing['year'], date=filing['date'], url=filing['url'], status='unreadable', plans=[], leads=[], ratios=[])
        reports.append(report)
        try:
            pages, total = public_pages(filing['url'], filing['document_id'], 480)
        except MarketUnavailable:
            continue
        if not verified_year(pages, filing):
            report['status'] = 'unverified'
            continue
        report.update(status='read', total=total, scanned=len(pages), readable=sum(len(compact(page)) >= 30 for page in pages),
                      plans=management_plans(pages, filing['year']), leads=note_leads(pages), sales=reported_sales(pages, filing['year']))
        if '银行' in (filing['industry'] or ''):
            report['ratios'] = bank_ratios(pages, filing['year'])
        if industrial and filing['industry'] == anchor['industry']:
            report['amounts'] = note_amounts(pages,filing.get('inventory'))
            try:
                report['pairs'], report['pair_page'] = annual_pairs(pages, filing['year'])
                report['adjusted'] = bool(RESTATED.search(compact(pages[report['pair_page'] - 1])))
            except Incomparable as error:
                report['pair_issue'] = str(error)
        elif industrial:
            report['pair_issue'] = '行业口径发生变化'
    if len(reports) == 2:
        settle_plans(reports[1], reports[0])
    return dict(code=code, requested=period, document=anchor['document_id'], cutoff=anchor['date'], reports=reports,
                replay=replay(selected, reports) if industrial else None,
                status='matched' if reports and all(item['status'] == 'read' for item in reports) else 'missing')
