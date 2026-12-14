"""Evidence-linked reading of same-scope metrics in an assessed interim report."""

from app.interim_claims import period_scope
from app.periodic import dec


def _sources(*groups):
    return list({(s['report_id'], s['evidence_id']): s for group in groups for s in group}.values())


def _direction(n):
    return '上升' if n > 0 else '下降' if n < 0 else '持平'


def _movement(row, basis, cumulative=False):
    value = dec(row.get(basis))
    if basis == 'yoy':
        base = dec(row.get('previous' if cumulative else 'yoy_previous'))
        current = dec(row.get('value' if cumulative else 'current'))
        if row.get('yoy_na') or (base is not None and row['unit'] == '元' and base <= 0):
            return None
        if base is not None and current is not None:
            return current - base if row['unit'] == '%' else (current - base) / base * 100
    return value


def interim_diagnosis(view):
    scopes = [('single', view['rows']), ('total', view['cumulative'])]
    scopes = [(kind, {r['key']: r | {'amount': dec(r.get('value' if kind == 'total' else 'current'))} for r in rows})
              for kind, rows in scopes]
    cards = []

    def add(key, title, scope, detail, *sources, note=''):
        cards.append({'id': key, 'title': title, 'scope': scope, 'detail': detail,
                      'sources': _sources(*sources), 'note': note})

    def movement_card(keys, key, title, describe):
        if view['risky']:
            return
        for kind, rows in scopes:
            if any(k not in rows for k in keys):
                continue
            entries = [rows[k] for k in keys]
            for basis, label, source_key in [('yoy', '同比', 'yoy_sources'), ('qoq', '环比', 'prior_sources')]:
                vals = [_movement(r, basis, kind == 'total') for r in entries]
                if any(v is None for v in vals):
                    continue
                detail, note = describe(*vals)
                if basis == 'yoy' and any(r.get('yoy_basis') == 'disclosed' and
                                          r.get('previous' if kind == 'total' else 'yoy_previous') is None for r in entries):
                    note = '含报告披露的同比增幅。' + note
                add(key, title, period_scope(view, kind) + label, detail,
                    *(r['sources'] + r.get(source_key, []) for r in entries), note=note)
                return

    def growth(revenue, profit):
        gap = profit - revenue
        relation = '两者增速相同。' if not gap else f'归母净利润增速比收入{"高" if gap > 0 else "低"} {abs(gap):.2f} 个百分点。'
        return (f'营业收入 {revenue:+.2f}%，归母净利润 {profit:+.2f}%。{relation}',
                '增速差描述本期表现，不能单独证明经营持续收缩或扩张。')

    def margin(gross, net):
        gap = gross - net
        apart = '两者差额未变。' if not gap else f'两者差额{"扩大" if gap > 0 else "缩小"} {abs(gap):.2f} 个百分点。'
        return (f'毛利率变动 {gross:+.2f} 个百分点，归母净利率变动 {net:+.2f} 个百分点。{apart}',
                '两个比率的分化不能单独归因到某个产品、价格、费用或税负。')

    movement_card(('revenue', 'profit'), 'growth', '收入和利润是否同步？', growth)
    movement_card(('gross_margin', 'net_margin'), 'margin', '毛利率和净利率差在哪？', margin)

    def underlying(profit, deducted):
        gap = deducted - profit
        detail = '两者增速相同。' if not gap else f'扣非增速比归母净利润{"高" if gap > 0 else "低"} {abs(gap):.2f} 个百分点。'
        return (f'归母净利润 {profit:+.2f}%，扣非归母净利润 {deducted:+.2f}%。{detail}',
                '增速差反映扣除非经常性损益后的表现；不能仅凭差值确定是哪一笔收益或损失造成。')

    movement_card(('profit', 'deducted_profit'), 'deducted_profit', '扣非利润跟上了吗？', underlying)

    for kind, rows in scopes:
        cash, profit = rows.get('cashflow'), rows.get('profit')
        if not cash or not profit or cash['amount'] is None or profit['amount'] is None:
            continue
        c, p = cash['amount'], profit['amount']
        if p > 0 and c < 0:
            detail = '归母净利润为正，但经营现金净流出。'
        elif p > 0:
            detail = f'每 1 元归母净利润对应 {c / p:.2f} 元经营现金流。'
        else:
            detail = f'归母净利润{"为负" if p < 0 else "为零"}，经营现金流{"净流入" if c > 0 else "净流出" if c < 0 else "为零"}，不计算覆盖比率。'
        add('cash', '利润有没有现金支撑？', period_scope(view, kind), detail, cash['sources'], profit['sources'],
            note='经营现金流和归母净利润口径不同。这是同期间对照，不是利润到现金的逐项对账。')
        break

    for kind, rows in scopes:
        cash, capex, free = (rows.get(k) for k in ('cashflow', 'capex', 'free_cashflow'))
        if not all(r and r['amount'] is not None for r in (cash, capex, free)):
            continue
        f = free['amount']
        detail = f'扣除现金资本开支后，估算自由现金流{"为正" if f > 0 else "为负" if f < 0 else "为零"}。'
        if cash['amount'] > 0 > f:
            detail += '经营有现金净流入，但没有覆盖这期的资本开支。'
        add('investment', '经营现金能覆盖投资吗？', period_scope(view, kind), detail, free['sources'],
            note='估算自由现金流 = 经营现金流净额 − 现金口径资本开支。')
        break

    balance = {r['key']: r for r in view['balance']}
    leverage = balance.get('leverage') or {}
    last, now = dec(leverage.get('previous')), dec(leverage.get('value'))
    if last is not None and now is not None and not view['risky']:
        change = now - last
        add('balance', '资产负债率怎么变？', '期末较上年末',
            f'资产负债率由 {last:.2f}% 变为 {now:.2f}%，{_direction(change)}' +
            (f' {abs(change):.2f} 个百分点。' if change else '。'), leverage['sources'],
            note='这是资产负债表的时点比较，不能单凭负债率判断短期偿债能力。')
    return cards
