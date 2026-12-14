"""Read a later official filing; derive subsequent-period facts without model arithmetic."""
import re

from app.core import UNITS
from app.periodic import assess, dec, fmt, growth

ORDER = {'q1': 1, 'h1': 2, 'q3': 3, 'annual': 4}
LABELS = {'q1': '一季报', 'h1': '半年报', 'q3': '三季报', 'annual': '年报'}
TITLES = {'revenue': '营业收入', 'profit': '归母净利润', 'cashflow': '经营现金流净额',
          'gross_margin': '毛利率', 'net_margin': '归母净利率', 'receivables_share': '期末应收占全年收入',
          'inventory_share': '期末存货占全年收入'}


def identity(report):
    if report.get('synthetic'):
        return '', 0, None
    item, disclosure, profile = (report.get(k) or {} for k in ('interim', 'disclosure', 'profile'))
    extracted_code = item.get('code') if item else (profile.get('code') or {}).get('value')
    code = disclosure.get('code') or extracted_code or ''
    year = item.get('year') or (profile.get('year') or {}).get('value') or 0
    kind = {1: 'q1', 2: 'h1', 3: 'q3'}.get(item.get('quarter')) if item else 'annual'
    return code, int(year) if re.fullmatch(r'20\d{2}', str(year)) else 0, kind


def select_filing(report, catalog):
    code, year, kind = identity(report)
    if not re.fullmatch(r'\d{6}', code) or not year or not kind:
        return None
    rows = catalog.company_filings(code, year)
    if len({r['issuer'] for r in rows}) != 1:
        return None
    later = [r for r in rows if (r['year'], ORDER[r['kind']]) > (year, ORDER[kind])]
    if kind == 'annual':
        next_annual = [r for r in later if r['kind'] == 'annual']
        return min(next_annual, key=lambda r: r['year']) if next_annual else max(
            later, key=lambda r: (r['year'], ORDER[r['kind']]), default=None)
    return min(later, key=lambda r: (r['year'], ORDER[r['kind']]), default=None)


def filing_ref(row):
    return ({k: row[k] for k in ('id', 'year', 'kind', 'date', 'url')} |
            {'label': f"{row['year']} 年{LABELS[row['kind']]}"}) if row else None


def select_companion(report, later, catalog):
    _, year, kind = identity(report)
    if later and kind == 'h1' and later['year'] == year and later['kind'] == 'q3':
        return next((r for r in catalog.company_filings(later['code'], year)
                     if r['issuer'] == later['issuer'] and r['year'] == year and r['kind'] == 'q1'), None)
    return None


def _fact(key, scope, comparison, current, previous, change, unit, pages, baseline_pages=()):
    pages = sorted({p for p in pages if p})
    a, b, c = dec(current), dec(previous), dec(change)
    if key not in TITLES or a is None or not pages or (b is None and c is None):
        return None
    delta = a-b if b is not None else c
    conflict = False
    if unit == '元' and b is not None:
        calculated = dec(growth(a, b))
        conflict = c is not None and calculated is not None and abs(c - calculated) > dec('0.05')
        c = calculated
    return {'key': key, 'label': TITLES[key], 'scope': scope, 'comparison': comparison,
            'current': fmt(a), 'previous': fmt(b), 'change': fmt(c), 'unit': unit,
            'amount_change': fmt(delta) if b is not None and unit == '元' else None,
            'rate_conflict': conflict,
            'basis': '披露增幅' if b is None else '按可比数据复算',
            'direction': '上升' if delta > 0 else '下降' if delta < 0 else '持平',
            'page': pages[0], 'pages': pages, 'baseline_pages': sorted({p for p in baseline_pages if p})}


def _interim_facts(current, latest, companion, companion_row):
    first, second = current.get('interim'), latest['interim']
    paired = (first and first['year'] == second['year'] and second['quarter'] == first['quarter'] + 1
              and not (first['risky'] or second['risky']))
    if paired and first['code'] != second['code']:
        current = current | {'interim': first | {'code': second['code']}}
    bases = ([companion | {'interim': companion['interim'] | {'code': second['code']}}] if companion else [])
    view = assess(latest, [current, *bases] if paired else [])
    get_pages = lambda sources, rid: [s['page'] for s in sources if s.get('report_id') == rid]
    official, baseline = latest['id'], current.get('id')
    facts = {}
    for r in view['rows']:
        if paired and r['delta'] is not None:
            sources = r['sources'] + r['prior_sources']
            fact = _fact(r['key'], '单季', '环比', r['current'], r['prior'], r['qoq'], r['unit'],
                         get_pages(r['sources'], official), get_pages(sources, baseline))
            if fact and companion and (pages := get_pages(sources, companion['id'])):
                fact['companion'] = {'filing': filing_ref(companion_row), 'pages': sorted(set(pages))}
        else:
            sources = r['sources'] + r['yoy_sources'] + (r['yoy_previous_sources'] if r.get('yoy_previous') is not None else [])
            fact = _fact(r['key'], '单季', '同比', r['current'], r.get('yoy_previous'), r['yoy'], r['unit'],
                         get_pages(sources, official), get_pages(sources, baseline))
            if fact and companion and (pages := get_pages(sources, companion['id'])):
                fact['companion'] = {'filing': filing_ref(companion_row), 'pages': sorted(set(pages))}
        if fact:
            facts[r['key']] = fact
    for r in view['cumulative']:
        if r['key'] in facts:
            continue
        scope = {1: '单季', 2: '半年累计', 3: '前三季度累计'}[view['quarter']]
        previous = r.get('previous') if not view['risky'] and not r.get('yoy_na') else None
        fact = _fact(r['key'], scope, '同比', r['value'], previous, r['yoy'], r['unit'], get_pages(r['sources'], official))
        if fact:
            facts[r['key']] = fact
    return facts


def _annual_facts(latest, year):
    diagnosis = latest.get('diagnosis') or {}
    rows = {r['id']: r for r in diagnosis.get('facts', [])}
    facts = {}
    for key in ('revenue', 'profit', 'cashflow'):
        r = rows.get(key) or {}
        unit = UNITS.get(r.get('unit'))
        a, b = dec(r.get('current')), dec(r.get('previous'))
        if (unit and a is not None and b is not None and not r.get('disclosed_not_applicable')
                and (r.get('period'), r.get('previous_period')) == (f'{year}年度', f'{year - 1}年度')):
            facts[key] = _fact(key, '全年', '同比', a*unit, b*unit, growth(a, b), '元', [r.get('page')])
    for r in diagnosis.get('indicators', []):
        key = 'net_margin' if r['id'] == 'attributable_margin' else r['id']
        linked = [rows.get(k) for k in r.get('fact_ids', [])]
        if key in TITLES and linked and all(f and (f.get('period'), f.get('previous_period')) ==
                                             (f'{year}年度', f'{year - 1}年度') for f in linked):
            facts[key] = _fact(key, '全年', '同比', r['current'], r['previous'], r['change_pp'], '%',
                               [f.get('page') for f in linked])
    return facts


def _matches(report, row):
    code, year, kind = identity(report | {'disclosure': None})
    return code in (row['code'], row['disclosed_code']) and (year, kind) == (row['year'], row['kind'])


def check_filing(current, row, load, *, companion=None):
    ref = filing_ref(row)
    companion_unavailable = False

    def result(status, note, facts=(), continuity=()):
        return {'status': status, 'note': note, 'filing': ref, 'facts': list(facts),
                'companion': filing_ref(companion), 'companion_unavailable': companion_unavailable,
                'continuity': list(continuity)}

    if not row:
        if not identity(current)[1] or not identity(current)[0]:
            return result('not_found', '当前报告的证券代码或期间未能确认，无法匹配后续公告。')
        return result('not_found', '当前官方公告目录未找到可匹配的后续财报，不能判断变化是否延续。')
    try:
        latest = load(row)
    except Exception:
        return result('unavailable', '已找到后续公告，但未能下载或解析原文，本次没有跨期结论。')
    if not _matches(latest, row):
        return result('unverified', '后续文件未能通过证券代码与报告期核对，本次不比较。')
    base = None
    if companion:
        try:
            doc = load(companion)
            if _matches(doc, companion) and not doc['interim']['risky']:
                base = doc
        except Exception:
            pass
        companion_unavailable = base is None
    metrics = (_annual_facts(latest, row['year']) if row['kind'] == 'annual' else
               _interim_facts(current, latest, base, companion))
    facts = [metrics[k] for k in TITLES if metrics.get(k)]
    if not facts:
        return result('no_comparison', '已读取后续官方原文，但没有提取到可比指标，本次不比较。')
    notes = ['已核对官方财报。']
    if any(f['comparison'] == '环比' for f in facts):
        notes.append('环比按相邻单季计算。')
    if any(f['comparison'] == '同比' for f in facts):
        notes.append('同比以该报告的上年同期为基准，不与原报告直接相减。')
    if companion_unavailable:
        notes.append('一季报未能通过校验，无法用半年报还原第二季度。')
    if any(f['rate_conflict'] for f in facts):
        notes.append('部分披露增幅与表内金额不一致，相关增幅以可比金额复算。')
    continuity = []
    _, year, kind = identity(current)
    if kind == row['kind'] == 'annual' and row['year'] == year + 1:
        original = _annual_facts(current, year)
        for key in ('revenue', 'profit', 'cashflow', 'gross_margin', 'net_margin'):
            before, after = original.get(key), metrics.get(key)
            # A restated comparison year is not silently treated as the amount originally published.
            if not before or not after or before['current'] != after['previous']:
                continue
            a, b = before['direction'], after['direction']
            conclusion = (f'连续两年同比{a}' if a == b and a != '持平' else
                          f'由同比{a}转为同比{b}' if a != b else '')
            if conclusion:
                continuity.append({'label': before['label'], 'conclusion': conclusion,
                                   'baseline_pages': before['pages'], 'page': after['page']})
    return result('checked', ''.join(notes), facts, continuity)


def verification_is_fresh(saved, row, companion=None):
    return bool(saved and saved.get('status') != 'unavailable' and not saved.get('companion_unavailable')
                and saved.get('filing') == filing_ref(row) and saved.get('companion') == filing_ref(companion))
