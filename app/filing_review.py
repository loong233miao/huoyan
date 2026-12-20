"""Cross-check the direct cash statement and concentration disclosures against sourced facts."""

from app.narrative import money
from app.periodic import dec, statement_pairs, text_evidence


def _change(amount):
    if not amount:
        return '持平'
    return ('增加 ' if amount > 0 else '减少 ') + money(abs(amount))


def direct_cash(report, facts, year):
    cash = facts.get('cashflow')
    if not cash or cash.before is None or (report.get('interim_view') or {}).get('risky'):
        return None
    view = report.get('interim_view') or {}
    period = dict(year=year, quarter=view.get('quarter', 4), half_year=view.get('half_year', False))
    pages = text_evidence(report)
    tables = statement_pairs(report, pages, period, cash_review=True)
    matches = []
    for _, rows in tables:
        if not {'collections', 'purchases', 'inflow', 'outflow', 'cashflow'} <= rows.keys():
            continue
        pairs = {key: (dec(row['value']), dec(row['previous'])) for key, row in rows.items()}
        if pairs['cashflow'] != (cash.now, cash.before) or any(None in pair for pair in pairs.values()):
            continue
        if any(min(pair) < 0 for key, pair in pairs.items() if key != 'cashflow'):
            continue
        if any(pairs['inflow'][side] - pairs['outflow'][side] != pairs['cashflow'][side]
               or pairs['collections'][side] > pairs['inflow'][side]
               or pairs['purchases'][side] > pairs['outflow'][side] for side in (0, 1)):
            continue
        if 'rebate' in pairs and any(pairs['rebate'][side] + pairs['collections'][side] > pairs['inflow'][side]
                                     for side in (0, 1)):
            continue
        if facts.get('capex') and 'capex' in pairs:
            if (facts['capex'].now, facts['capex'].before) != pairs['capex']:
                continue
        refs = [ref for row in rows.values() for ref in row['sources']]
        if not all(ref.get('evidence_id') and isinstance(ref.get('page'), int) and ref['page'] > 0 for ref in refs):
            continue
        matches.append((pairs, refs))
    if len(matches) == 1:
        return matches[0]


def _top_five(report):
    if not report or not report.get('id'):
        return None
    disclosures = (report.get('profile') or {}).get('disclosures') or []
    rows = [row for row in disclosures if row.get('id') == 'top5_customers']
    if len(rows) != 1 or rows[0].get('unit') != '%':
        return None
    row = rows[0]
    value = dec(row.get('value'))
    if value is None or not 0 <= value <= 100 or row.get('report_id', report['id']) != report['id']:
        return None
    for page in text_evidence(report):
        if not page.get('id') or row.get('evidence_id') != page['id'] or row.get('page') != page.get('page'):
            continue
        if not isinstance(row.get('page'), int) or row['page'] <= 0:
            continue
        text = ''.join(page['text'].split()).replace('％', '%')
        if f'前五名客户合计销售金额占年度销售总额比例{row["value"]}%' in text:
            return value, dict(report_id=report['id'], evidence_id=page['id'], page=page['page'])


def concentration(report, previous):
    current = _top_five(report)
    if not current:
        return None
    value, ref = current
    refs = [ref]
    earlier = _top_five(previous)
    detail = f'前五名客户占年度销售额的 {value:.2f}%。'
    if earlier:
        detail += f'上年为 {earlier[0]:.2f}%，变化 {value-earlier[0]:+.2f} 个百分点。'
        refs.append(earlier[1])
    exposure = value / 10
    stress = f'假设这五家合计采购额减少 10%，其他客户不变且没有替代订单，年度销售额将减少约 {exposure:.2f}%。'
    if value == 100:
        offset = '其余客户销售占比为零，只能另找增量。'
    else:
        offset = f'要补平差额，其余客户销售额需增长约 {100*exposure/(100-value):.2f}%。'
    return dict(id='customer_exposure', title='如果前五名客户少买，其他客户补得上吗？', detail=detail,
                alternative=stress + offset, limit='不假定两年的客户名单相同。销售集中不等于应收集中，更不能证明虚增收入。',
                sources=refs, share=str(value), offset=offset)


def cash_evidence(facts, direct):
    revenue = facts['revenue']
    if not direct or revenue.now <= 0:
        return []
    pairs, refs = direct
    received, before = pairs['collections']
    paid, earlier = pairs['purchases']
    cash, old_cash = pairs['cashflow']
    delta = cash - old_cash
    sales_change, purchase_change = received - before, paid - earlier
    residual = delta - sales_change + purchase_change
    ratio, old_ratio = received / revenue.now, before / revenue.before
    extra = received - before * revenue.now / revenue.before
    adjusted = cash - extra
    sources = revenue.sources + facts['cashflow'].sources + refs
    detail = (f'销售收现从 {money(before)} 变为 {money(received)}，同比{_change(sales_change)}；'
              f'采购付现从 {money(earlier)} 变为 {money(paid)}，同比{_change(purchase_change)}。'
              f'其余经营收支净额{_change(residual)}，三项合计使经营现金净额{_change(delta)}。')
    if 'rebate' in pairs:
        rebate, old_rebate = pairs['rebate']
        detail += f'其中税费返还{_change(rebate-old_rebate)}，已算在其余收支中。'
    check = dict(id='direct_cash', title='经营现金变动，来自销售收现还是采购付款？', detail=detail,
                 alternative=f'两期合并现金流量表的流入小计减流出小计，均与经营现金净额核对一致。本期为 {money(cash)}。',
                 limit='这里按实际收付款拆分。应付、应收与存货调节是同一笔经营现金的另一种解释，不能再加一次。', sources=sources)
    if delta > 0 and adjusted <= old_cash:
        finding = '销售收现相对收入的改善决定了经营现金能否增长'
    elif delta > 0 and extra <= 0:
        finding = '经营现金增加，但每百元收入收到的销售款没有增加'
    elif delta > 0:
        finding = '销售收现相对收入改善，但并非经营现金增长的唯一支撑'
    elif extra > 0:
        finding = '销售收现相对收入改善，仍没能带动经营现金增长'
    elif adjusted > old_cash:
        finding = '按上期收现比例测算，经营现金原本可以增长'
    else:
        finding = '只恢复上期销售收现比例，经营现金也不会增长'
    compare = (f'每百元营业收入对应销售收现从 {old_ratio*100:.2f} 元变为 {ratio*100:.2f} 元。'
               f'按本期收入、上期收现比例测算，实际销售收现比该基准{_change(extra)}。')
    alternative = (f'保持其他收支不变，只把销售收现比例换回上期，经营现金净额将为 {money(adjusted)}，'
                   f'比上期{_change(adjusted-old_cash)}。')
    limit = ('销售收现可能含税、预收及收回旧款，不能当作当期应收回款率。'
             '若下期比例回落或长账龄应收增加，就要重新判断收款质量。')
    debate = dict(id='collection_test', title='现金增长能证明客户付款更快吗？', finding=finding, detail=compare,
                  alternative=alternative, limit=limit, sources=sources, ratio=str(ratio*100), previous_ratio=str(old_ratio*100),
                  extra=str(extra), adjusted=str(adjusted))
    return [check, debate]


def review(report, previous, facts, direct):
    items = cash_evidence(facts, direct)
    if not report.get('interim_view'):
        customers = concentration(report, previous)
        if customers:
            items.append(customers)
    return items


def reverse_basis(facts):
    revenue, profit = facts['revenue'], facts.get('deducted_profit')
    if revenue.now <= 0 or not profit or profit.now <= 0:
        return None
    return dict(profit=str(profit.now), revenue=str(revenue.now), sources=revenue.sources + profit.sources)
