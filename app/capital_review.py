"""Compare capital commitments with subsequent operating results, without inferring capacity."""

import re

from app.narrative import money
from app.periodic import dec, text_evidence


def _valid(pair):
    return pair and pair.before is not None and min(pair.now, pair.before) >= 0


def _card(key, title, detail, limit, pairs, refs=(), **extra):
    sources = [ref for pair in pairs for ref in pair.sources] + list(refs)
    unique = {(ref['report_id'], ref['page']): ref for ref in sources}
    return dict(id=key, title=title, detail=detail, limit=limit, sources=list(unique.values()), **extra)


def _total(block, label):
    matches = re.findall(label + r'[:：]?([\d,.]+)(?![\d,.%％])', block)
    if len(matches) != 1:
        return None
    cells = re.findall(r'(?:\d{1,3}(?:,\d{3})+|\d+)\.\d{2}', matches[0])
    if ''.join(cells) != matches[0]:
        return None
    values = [dec(cell) for cell in cells]
    if len(values) >= 2 and sum(values[:-1]) == values[-1]:
        return values[-1]


def _rollforward(block):
    values = [_total(block, rf'{index}[.、．]{label}') for index, label in enumerate(
        ('期初余额', '本期增加金额', '本期减少金额', '期末余额'), start=1)]
    if None not in values and values[0] + values[1] - values[2] == values[3]:
        return values


def _notes(report, fixed):
    pages = text_evidence(report)
    found = []
    for index, page in enumerate(pages):
        text = ''.join(page.get('text', '').split())
        header = re.search(r'[（(]1[）)]固定资产情况单位[:：]元(?:币种[:：]人民币)?项目.{1,120}?合计一、账面原值', text)
        if not header or not isinstance(page.get('page'), int) or page['page'] <= 0 or not page.get('id'):
            continue
        section = text[header.end():]
        refs = []
        for offset, part in enumerate(pages[index:index+3]):
            if part.get('page') != page['page'] + offset or not part.get('id'):
                break
            if offset:
                section += ''.join(part.get('text', '').split())
            refs.append(dict(report_id=report['id'], evidence_id=part['id'], page=part['page']))
            if '2.期初账面价值' in section:
                break
        section = re.sub(r'(?<=\.\d{2})(?=[1-4][.、．](?:期初|期末|本期))', '|', section)
        match = re.match(r'(.+?)二、累计折旧(.+?)三、减值准备(.*?)四、账面价值(.+?2\.期初账面价值[\d,.]+)', section)
        if not match or re.search('母公司财务报表|调整前|调整后|单位[:：]', match[0]):
            continue
        original, accumulated = _rollforward(match[1]), _rollforward(match[2])
        if not original or not accumulated:
            continue
        if (_total(match[4], r'1\.期末账面价值'), _total(match[4], r'2\.期初账面价值')) != (fixed.now, fixed.before):
            continue
        opening, closing = original[0] - accumulated[0], original[3] - accumulated[3]
        if (opening, closing) != (fixed.before, fixed.now) and (
                _total(match[3], r'1\.期初余额'), _total(match[3], r'4\.期末余额')) != (opening-fixed.before, closing-fixed.now):
            continue
        transfer = _total(match[1], '在建工程转入')
        charge = _total(match[2], r'[（(]1[）)]计提(?:折旧)?')
        if transfer is None or transfer > original[1] or charge is None or charge > accumulated[1]:
            continue
        found.append((transfer, charge, original[1], refs))
    return found[0] if len(found) == 1 else None


def _pressure(facts, bridge, notes, fixed):
    revenue = facts['revenue']
    construction = facts.get('construction')
    parts, pairs, refs = [], [revenue], []
    if notes:
        transfer, charge, additions, pages = notes
        refs.extend(pages)
        pairs.append(fixed)
        parts.append(f'固定资产原值本期增加 {money(additions)}，其中在建工程转入 {money(transfer)}。固定资产附注本期计提折旧 {money(charge)}。')
    if bridge:
        now, old = bridge[0].get('depreciation', (None, None))
        if now is not None and old is not None and min(now, old) >= 0:
            parts.append(f'现金流调节表的固定资产等折旧从 {money(old)} 变为 {money(now)}，占收入比例从 {old/revenue.before*100:.2f}% 变为 {now/revenue.now*100:.2f}%。')
            refs.extend(bridge[1])
            if notes and charge != now:
                parts.append('调节表的折旧范围与固定资产附注可能不同，两数不相加。')
    scenario = None
    if _valid(construction) and construction.now > 0:
        pairs.append(construction)
        scenario = dict(base=str(construction.now), revenue=str(revenue.now))
        parts.append(f'若期末在建工程 {money(construction.now)} 全部在下期初转固，假设零残值、10 年直线折旧，全年新增折旧约 {money(construction.now/10)}。')
    if not parts:
        return None
    title = '转固之后，折旧要靠多少新业务消化？' if scenario else '折旧负担发生了什么变化？'
    return _card('depreciation_test', title, ''.join(parts),
                 '在建工程不一定全部形成可折旧资产。试算不重复计入已转固项目，不预测实际投产日或利润；折旧也不等于当期现金支出。',
                 pairs, refs, scenario=scenario)


def _review(facts, previous):
    revenue, old_revenue = facts['revenue'], previous.get('revenue')
    if not old_revenue or old_revenue.now != revenue.before:
        return None
    for key, label in [('construction', '在建工程'), ('fixed_assets', '固定资产'), ('research', '研发费用'), ('intangibles', '无形资产')]:
        current, prior = facts.get(key), previous.get(key)
        if not _valid(prior) or not _valid(current) or prior.now <= prior.before or current.before != prior.now:
            continue
        detail = (f'上年{label}从 {money(prior.before)} 增至 {money(prior.now)}，本年为 {money(current.now)}。'
                  f'本年收入同比 {revenue.growth:+.2f}%。')
        pairs = [current, prior, revenue, old_revenue]
        profit = facts.get('deducted_profit') or facts.get('profit')
        if profit and profit.before is not None:
            name = '扣非归母' if profit is facts.get('deducted_profit') else '归母'
            detail += f'{name}利润变动 {money(profit.now-profit.before)}。'
            pairs.append(profit)
        cash = facts.get('cashflow')
        if cash and cash.before is not None:
            detail += f'经营现金净额变动 {money(cash.now-cash.before)}。'
            pairs.append(cash)
        if len(pairs) == 4:
            return None
        supported = revenue.now > revenue.before and all(pair.now > pair.before and pair.now > 0 for pair in pairs[4:])
        title = '上年投入增加，后续经营指标同步改善' if supported else '上年投入增加，后续经营表现尚未同步改善'
        return _card('capital_review', title, detail, '仅对照同公司前后两份年报，不能据此把经营变化归因于某个项目，也不是事前预测记录。', pairs)


def _earnings(facts, sector):
    revenue, profit = facts['revenue'], facts.get('profit')
    if not profit or profit.before is None:
        return []
    old = profit.before / revenue.before
    rate = profit.now / revenue.now
    scale = (revenue.now-revenue.before) * old
    detail = (f'每百元收入对应的归母利润由 {old*100:.2f} 元变为 {rate*100:.2f} 元。'
              f'按上年比例，收入变化对应归母利润变动 {money(scale)}，余下 {money(profit.now-profit.before-scale)} 来自利润占比变化。')
    limit = {'银行': '核对净息差、贷款质量和信用减值，不能把归母利润占比当成净息差。',
             '保险': '区分保险服务业绩、投资收益和赔付变动，不能把归母利润占比当成承保利润率。'}.get(
                 sector, '归母利润占比还会受非经常损益、税费和少数股东损益影响，不能单凭占比判断主营回报。')
    return [_card('financial_mix', '收入变动能解释多少归母利润变化？', detail, limit, [revenue, profit])]


def analyze(report, facts, previous, bridge, sector):
    revenue = facts['revenue']
    if revenue.now <= 0 or revenue.before <= 0:
        return []
    if sector in ('银行', '保险') or report.get('interim_view'):
        return _earnings(facts, sector)
    fixed, construction, assets = (facts.get(key) for key in ('fixed_assets', 'construction', 'assets'))
    cards = []
    if _valid(assets) and any(sum(getattr(pair, side) for pair in (fixed, construction) if _valid(pair)) > getattr(assets, side)
                              for side in ('now', 'before')):
        return []
    if _valid(fixed) and fixed.now > 0 and fixed.before > 0:
        pairs = [fixed, revenue]
        burden = revenue.before * fixed.now / fixed.before
        detail = (f'固定资产从 {money(fixed.before)} 变为 {money(fixed.now)}（{fixed.growth:+.2f}%），收入同比 {revenue.growth:+.2f}%。'
                  f'要维持上年收入与期末固定资产之比，本年收入需为 {money(burden)}，实际为 {money(revenue.now)}，相差 {money(revenue.now-burden)}。')
        if _valid(construction):
            detail += f'在建工程从 {money(construction.before)} 变为 {money(construction.now)}。'
            pairs.append(construction)
        if _valid(facts.get('capex')):
            detail += f'本期购建长期资产支付现金 {money(facts["capex"].now)}，不是本期转固额。'
            pairs.append(facts['capex'])
        title = '收入相对期末固定资产上升' if revenue.now > burden else '收入相对期末固定资产下降' if revenue.now < burden else '收入与期末固定资产同步变化'
        cards.append(_card('asset_test', title, detail, '期末净额受折旧、处置和并购影响，不是平均资产周转率或产能利用率。先查新增项目投产月份和后续订单。', pairs))
    research, intangible = facts.get('research'), facts.get('intangibles')
    statement = facts.get('statement_revenue')
    if _valid(research) and research.now > 0 and statement and (statement.now, statement.before) == (revenue.now, revenue.before):
        detail = (f'研发费用由 {money(research.before)} 变为 {money(research.now)}，占收入比例由 '
                  f'{research.before/revenue.before*100:.2f}% 变为 {research.now/revenue.now*100:.2f}%。'
                  f'若维持上年的费用率，本期研发费用与实际的差额为 {money(revenue.now*research.before/revenue.before-research.now)}。')
        pairs = [revenue, research]
        if _valid(intangible):
            detail += f'无形资产账面净额变化 {money(intangible.now-intangible.before)}。'
            pairs.append(intangible)
        position = 0 if not _valid(fixed) or research.now >= fixed.now else len(cards)
        cards.insert(position, _card('research_test', '研发费用跟上收入了吗？', detail, '研发费用不包括全部资本化投入，无形资产也可能来自外购。还要核对产品收入及开发支出转入。', pairs))
    pressure = _pressure(facts, bridge, _notes(report, fixed) if _valid(fixed) else None, fixed)
    review = _review(facts, previous)
    results = [card for card in (review, *cards, pressure) if card]
    return results or _earnings(facts, sector)
