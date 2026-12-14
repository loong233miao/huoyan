"""Produce a local, evidence-linked readout without asking the reader to search."""

import re

from app.interim_claims import period_scope
from app.narrative import money
from app.periodic import dec


_AMOUNT = r'[-−+]?\s*(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?'
_CHANGE_ROW = re.compile(
    rf'^\s*(?P<label>[\u4e00-\u9fff][\u4e00-\u9fff（）()、及\s]{{0,25}}?)\s+'
    rf'(?P<current>{_AMOUNT})\s+(?P<previous>{_AMOUNT})\s+{_AMOUNT}\s*[%％]', re.M)
_NEXT_NUMBERED_ROW = re.compile(rf'^[ \t]*[\u4e00-\u9fff（）()、及 \t]{{1,26}}[ \t]+{_AMOUNT}', re.M)
_REASON = re.compile(r'^(主要(?:原因(?:是|为|系)|系|由于|是|为)|系因|由于|因为)[^。；]{3,100}[。；]')


def _table_reason(report, label, current, previous):
    matches = []
    for entry in report.get('evidence', []):
        if entry.get('method') == 'ocr':
            continue
        text = entry.get('text') or ''
        heading = re.search(r'变动幅度\s+主要(?:变动)?原因', text)
        if not heading:
            continue
        text = text[heading.end():]
        rows = list(_CHANGE_ROW.finditer(text))
        for i, row in enumerate(rows):
            if (re.sub(r'\s+', '', row['label']) != label or dec(row['current']) != current
                    or dec(row['previous']) != previous):
                continue
            end = rows[i + 1].start() if i + 1 < len(rows) else len(text)
            raw = text[row.end():end].strip()
            if next_line := _NEXT_NUMBERED_ROW.search(raw):
                raw = raw[:next_line.start()]
            # Stop at the next numeric row and require a complete, explicitly stated reason.
            joined = re.sub(r'(?<=[\u4e00-\u9fff])\s+(?=[\u4e00-\u9fff])', '', raw)
            reason = _REASON.match(re.sub(r'\s+', ' ', joined))
            if reason:
                matches.append((reason.group(), entry))
    if matches and len({quote for quote, _ in matches}) == 1:
        return matches[0]
    return None


def _anchor(report_id, value):
    return {'report_id': report_id, 'page': value.get('page'), 'evidence_id': value.get('evidence_id') or value.get('id')}


def _add_interim(report, view, add):
    if view.get('risky'):
        return
    scopes = [('single', view.get('rows', []), 'current'), ('total', view.get('cumulative', []), 'value')]
    for scope, rows, field in scopes:
        data = {row['key']: row for row in rows if row.get('unit') == '元'}
        cash, capex, profit = (data.get(key, {}) for key in ('cashflow', 'capex', 'profit'))
        c, x, p = (dec(row.get(field)) if row.get('sources') else None for row in (cash, capex, profit))
        if c is None or ((x is None or x < 0) and p is None):
            continue
        detail = f'经营现金流净额 {money(c)}。'
        title = '经营现金与利润的兑现情况'
        limit = '经营现金流与归母净利润是同期间对照，不是逐项勾稽。'
        sources = cash['sources'][:]
        if x is not None and x >= 0:
            title = ('经营现金未覆盖现金资本开支' if c < x else '经营现金覆盖了现金资本开支')
            detail += f'现金资本开支 {money(x)}，估算自由现金流 {money(c - x)}。'
            limit = '估算自由现金流只反映本期经营现金与现金资本开支的差额，不能据此判断回款变慢。'
            sources += capex['sources']
        if p is not None:
            detail += f'归母净利润 {money(p)}。'
            if p > 0:
                detail += f'每 1 元归母净利润对应 {c / p:.2f} 元经营现金流。'
            sources += profit['sources']
        add('cash', title, period_scope(view, scope), detail, sources, limit)
        break

    balance = {row['key']: row for row in view.get('balance', [])}
    for key, label in [('receivables', '应收账款'), ('inventory', '存货')]:
        row = balance.get(key, {})
        current, previous = (dec(row.get(k)) for k in ('value', 'previous'))
        if row.get('unit') != '元' or current is None or previous is None or current == previous or not row.get('sources'):
            continue
        direction = '增加' if current > previous else '减少'
        change = f'（{direction} {abs(current - previous) / previous * 100:.2f}%）' if previous > 0 else ''
        detail = f'{label}从上年末的 {money(previous)}{direction}至 {money(current)}{change}。'
        found = _table_reason(report, label, current, previous)
        limit = ('仅凭应收余额不能判断回款变快或变慢。' if key == 'receivables'
                 else '存货余额变动不能单独证明滞销或需求增长。')
        disclosure, refs = '', list(row['sources'])
        if found:
            disclosure, entry = found
            refs.append(_anchor(report['id'], entry))
        else:
            limit = '未核对到与该行两期金额匹配的明确变动说明。' + limit
        add(key, f'{label}较上年末{direction}', '期末较上年末', detail, refs, limit, disclosure)

    if not any(_margin(item, add) for item in view.get('margin_check', [])):
        for scope, rows, field in scopes:
            row = next((r for r in rows if r['key'] == 'gross_margin' and r['unit'] == '%'), {})
            before = dec(row.get('yoy_previous' if scope == 'single' else 'previous'))
            now = dec(row.get(field))
            if before is not None and now is not None and row.get('sources') and (scope == 'total' or row.get('yoy_sources')) and _margin({
                'scope': period_scope(view, scope) + '同比', 'margin': now, 'baseline': before,
                'change': now - before, 'previous_cost_share': 100 - before, 'cost_share': 100 - now,
                'sources': row['sources'] + row.get('yoy_sources', []),
            }, add):
                break
    growth = next((row for row in view.get('diagnosis', []) if row['id'] == 'growth'), None)
    if growth:
        add('growth', '收入与归母利润的增速对照', growth['scope'], growth['detail'], growth['sources'], growth.get('note', ''))


def _margin(item, add):
    change, margin, baseline, before, now = (dec(item.get(k)) for k in (
        'change', 'margin', 'baseline', 'previous_cost_share', 'cost_share'))
    if change is None or margin is None or baseline is None:
        return False
    direction = '下降' if change < 0 else '上升' if change > 0 else '持平'
    detail = f'毛利率由 {baseline:.2f}% 变为 {margin:.2f}%，{direction}'
    detail += f' {abs(change):.2f} 个百分点。' if change else '。'
    if before is not None and now is not None:
        detail += f'每百元营业收入对应的营业成本从 {before:.2f} 元变为 {now:.2f} 元。'
    refs = list(item.get('sources', []))
    if change < 0:
        for product in item.get('contributors', []):
            if (impact := dec(product.get('impact'))) is not None and impact < 0:
                detail += f'{product["name"]}对整体毛利率的同比贡献为 {impact:.2f} 个百分点。'
                refs += [product] + product.get('total_sources', [])
    if len(refs) > len(item.get('sources', [])):
        limit = '产品贡献包含收入权重及产品自身毛利率变化，不能直接等同于降价或成本上升。'
    elif change < 0:
        limit = '未得到与本比较口径相符的分产品贡献，不能归因到具体产品、售价或议价能力。'
    elif change > 0:
        limit = '整体毛利率上升，不等于所有产品的盈利能力都改善。'
    else:
        limit = '整体毛利率持平，不代表各产品的毛利率或收入权重没有变化。'
    return add('margin', f'毛利率{direction}', item['scope'], detail, refs, limit)


def _working_capital(rid, bridge, add):
    if bridge.get('unit') != '元' or any(not check.get('ok') for check in bridge.get('checks', [])):
        return
    lines = {row['id']: row for row in bridge.get('rows', [])}
    labels = {'inventory': '存货', 'receivables': '经营性应收', 'payables': '经营性应付'}
    amounts = {key: dec(lines.get(key, {}).get('current')) for key in labels}
    if any(value is None for value in amounts.values()):
        return
    net = sum(amounts.values())
    effect = '净占用' if net < 0 else '净释放' if net > 0 else '净影响'
    def describe(key, label):
        amount = amounts[key]
        if not amount:
            return f'{label}没有净影响'
        return f'{label}{"占用" if amount < 0 else "释放"} {money(abs(amount))}'

    impacts = [describe(key, label) for key, label in labels.items()]
    detail = '，'.join(impacts) + f'，合计{effect} {money(abs(net))}。'
    if amounts['payables'] > 0 and amounts['receivables'] + amounts['inventory'] < 0:
        extent = '部分' if net < 0 else '全部'
        detail += f'经营性应付增加，抵消了{extent}存货和应收的合计占用，不等于客户回款改善。'
    refs = [_anchor(rid, lines[key]) for key in labels]
    if add('working_capital', f'营运资金三项{effect} {money(abs(net))}', '年度 · 现金流量表补充资料', detail, refs,
           '这三项只解释现金流与合并净利润的部分差异。应付增加不等于客户回款改善，也不能单凭备货判断滞销。'):
        return net


def _add_annual(report, add):
    rid = report['id']
    bridge = report.get('bridge') or {}
    overview = None
    if bridge.get('status') == 'balanced' and all(check.get('ok') for check in bridge.get('checks', [])):
        total, net = bridge['total'], bridge['net_profit']
        improvement = ''
        c, p, last_c, last_p = (dec(row.get(key)) for row, key in (
            (total, 'current'), (net, 'current'), (total, 'previous'), (net, 'previous')))
        if c is not None and p is not None and p > 0:
            rate = c / p
            prior = last_c / last_p if last_c is not None and last_p and last_p > 0 else None
            improved = prior is not None and round(rate, 2) > round(prior, 2)
            title = '利润的现金兑现改善' if improved else '利润的现金兑现情况'
            detail = f'经营现金流净额 {money(c)}，合并净利润 {money(p)}；每 1 元合并净利润对应 {rate:.2f} 元经营现金流。'
            if prior is not None:
                detail += f'上年度每 1 元合并净利润对应 {prior:.2f} 元。'
            verified = add('cash', title, '年度 · 合并口径', detail, [_anchor(rid, bridge), _anchor(rid, total)],
                           '现金流量表补充资料勾稽一致，不代表审计结论，也不能据此预测后续现金流。')
            if verified and improved:
                improvement = f'每 1 元合并净利润对应的经营现金流从 {prior:.2f} 元升至 {rate:.2f} 元。'
        impact = _working_capital(rid, bridge, add)
        if improvement and impact is not None and impact < 0:
            overview = {'title': '利润兑现改善，现金花在哪？', 'scope': '年度 · 合并口径',
                        'detail': improvement + f'存货、经营性应收和应付三项合计占用 {money(abs(impact))} 现金。'}

    diag = report.get('diagnosis') or {}
    facts = {row['id']: row for row in diag.get('facts', [])}
    revenue, profit = (facts.get(key, {}) for key in ('revenue', 'profit'))
    rg, pg = (dec(row.get('actual_growth')) if row.get('status') in ('consistent', 'calculated') else None
              for row in (revenue, profit))
    if rg is not None and pg is not None and revenue.get('period') and revenue['period'] == profit.get('period') and revenue.get('previous_period') == profit.get('previous_period'):
        relative = '高于' if pg > rg else '低于' if pg < rg else '等于'
        add('growth', f'归母净利润增速{relative}营业收入', '年度同比',
            f'营业收入同比 {rg:+.2f}%，归母净利润同比 {pg:+.2f}%。两者相差 {abs(pg - rg):.2f} 个百分点。',
            [_anchor(rid, revenue), _anchor(rid, profit)], '增速差描述本年度表现，不足以单独说明增长来源或持续性。')

    gross = next((row for row in diag.get('indicators', []) if row['id'] == 'gross_margin'), {})
    before, now = dec(gross.get('previous')), dec(gross.get('current'))
    if before is not None and now is not None and before != now:
        change = dec(gross.get('change_pp'))
        _margin({'scope': '年度同比', 'margin': now, 'baseline': before, 'change': change if change is not None else now - before,
                 'previous_cost_share': 100 - before, 'cost_share': 100 - now,
                 'contributors': report.get('product_attribution', []),
                 'sources': [_anchor(rid, facts.get(key, {})) for key in ('statement_revenue', 'cost')]}, add)

    explanations = (report.get('narrative') or {}).get('explanations', [])
    item = next((row for key in ('revenue', 'receivables', 'inventory', 'gross_margin', 'research') for row in explanations
                 if row['id'] == key and row.get('verdict') == 'consistent' and row.get('detail') and row.get('reason')
                 and facts.get(key, {}).get('evidence_id')), None)
    if item:
        add('management', f'{item["label"]}变动与披露方向一致', '年度 · 披露核对', item['detail'],
            [_anchor(rid, facts[item['id']]), _anchor(rid, item)], '方向一致不代表已经独立证明变动原因。', item['reason'])
    return overview


def reading_summary(report):
    cards = []
    rid = report['id']
    original = {(e.get('id'), e.get('page')) for e in report.get('evidence', []) if e.get('method') != 'ocr'}

    def add(key, title, scope, detail, refs, limit, disclosure=''):
        sources = {}
        for r in refs:
            sid, eid, page = r.get('report_id'), r.get('evidence_id'), r.get('page')
            if not sid or not eid or not isinstance(page, int) or page < 1 or (sid == rid and (eid, page) not in original):
                return False
            sources[(sid, page)] = {'report_id': sid, 'evidence_id': eid, 'page': page}
        if not sources:
            return False
        cards.append({'id': key, 'title': title, 'scope': scope, 'detail': detail, 'limit': limit,
                      'disclosure': disclosure, 'sources': list(sources.values())})
        return True

    result = {'cards': cards}
    if report.get('interim_view') is not None:
        _add_interim(report, report['interim_view'], add)
    elif overview := _add_annual(report, add):
        result['overview'] = overview
    result['status'] = 'ready' if cards else 'insufficient'
    return result
