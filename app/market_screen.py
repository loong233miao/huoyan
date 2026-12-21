"""Cross-company comparisons on matched public data, never on a user's workspace."""

import json
import re
from bisect import bisect_left
from collections import defaultdict
from datetime import datetime

from app.company_search import company_initials, initials_query, search_text
from app.market import CHINA, MarketUnavailable
from app.market_facts import END, KINDS, TABLES, VERSION, gaps, match_statement, read_table
from app.business_review import quarter_checks, review
from app.business_evidence import comparisons
from app.industry_evidence import peer_breadth


FLOW = (*TABLES['INCOME'], *TABLES['CASHFLOW'])
SIZE = 20
JOIN = '''FROM periodic_disclosures AS docs CROSS JOIN market_facts AS facts
          USING (issuer,year,kind,document_id) WHERE facts.version=? AND docs.date<=?'''
FIELDS = '''SELECT facts.*, docs.name, docs.code, docs.disclosed_code, docs.board, docs.url, docs.date '''


def index(year, kind):
    return year * 4 + KINDS.index(kind)


def period_key(position):
    return f'{position // 4}Q{position % 4 + 1}'


def growth(now, base):
    if now is not None and base is not None and base > 0:
        return (now - base) * 100 / base


def difference(now, base):
    if now is not None and base is not None:
        return round(now - base, 2)


def profit_bridge(now, base):
    if None in (now['revenue'], base['revenue'], now['profit'], base['profit']) or min(now['revenue'], base['revenue']) <= 0:
        return None
    old_rate = base['profit'] / base['revenue']
    sales = round((now['revenue'] - base['revenue']) * old_rate, 2)
    change = difference(now['profit'], base['profit'])
    return dict(sales=sales, margin=difference(change, sales), change=change, prior=old_rate * 100,
                current=now['profit'] / now['revenue'] * 100)


def quarterly(history, position):
    current = history.get(position, {})
    if position % 4 == 0:
        return {key: current.get(key) for key in FLOW}
    prior = history.get(position - 1, {})
    return {key: difference(current.get(key), prior.get(key)) for key in FLOW}


def trailing(history, position):
    current = history.get(position, {})
    if position % 4 == 3:
        return {key: current.get(key) for key in FLOW}
    annual = history.get(position - position % 4 - 1, {})
    prior = history.get(position - 4, {})
    result = {}
    for key in FLOW:
        change = difference(current.get(key), prior.get(key))
        result[key] = round(annual[key] + change, 2) if annual.get(key) is not None and change is not None else None
    return result


def analyze(history, position):
    current = history[position]
    previous_year = history.get(position - 4, {})
    now, last, base, last_base = (quarterly(history, position - offset) for offset in (0, 1, 4, 5))
    yoy = {key: growth(now[key], base[key]) for key in FLOW}
    qoq = {key: growth(now[key], last[key]) for key in FLOW}
    ttm = trailing(history, position)
    prior_growth = growth(last['revenue'], last_base['revenue'])
    rates = {key: growth(current[key], previous_year.get(key)) for key in ('revenue', 'inventory', 'receivables')}
    flags = []
    if None not in (prior_growth, yoy['revenue']):
        if prior_growth <= 0 < yoy['revenue']:
            flags.append('turn')
        if prior_growth > 0 >= yoy['revenue']:
            flags.append('slow')
        if min(prior_growth, yoy['revenue']) > 0:
            flags.append('steady')
    if None not in (now['profit'], base['profit']):
        if base['profit'] < 0 < now['profit']:
            flags.append('recovery')
        if now['profit'] < 0 < base['profit']:
            flags.append('loss')
    if None not in (now['profit'], base['profit'], now['core'], base['core']):
        if now['profit'] > base['profit'] and now['core'] < base['core']:
            flags.append('diverge')
    industrial = bool(current['industry'] and not re.search('银行|保险|证券|金融|信托|期货', current['industry']))
    if industrial:
        if None not in (ttm['profit'], ttm['cash']) and ttm['cash'] < 0 < ttm['profit']:
            flags.append('cash')
        for key in ('inventory', 'receivables'):
            if rates[key] is not None and rates['revenue'] is not None and rates[key] > 0 and rates[key] - rates['revenue'] >= 15:
                flags.append(key)
    return dict(code=current['code'], name=current['name'], industry=current['industry'], board=current['board'],
                id=current['document_id'], year=current['year'], kind=current['kind'], url=current['url'],
                period=period_key(position), flags=flags, industrial=industrial, quarter=now, ttm=ttm,
                yoy=yoy, qoq=qoq, prior_growth=prior_growth, rates=rates, base=base, last=last)


def peer_stats(values, own):
    skip = bisect_left(values, own) if own is not None else len(values)
    count = len(values) - int(own is not None)
    if count < 3:
        return {'count': count, 'median': None, 'gap': None}
    middle = [values[idx + int(idx >= skip)] for idx in ((count - 1) // 2, count // 2)]
    median = sum(middle) / 2
    return {'count': count, 'median': median, 'gap': own - median if own is not None else None}


def compare(rows):
    groups = defaultdict(list)
    for row in rows:
        if row['industry']:
            for key in ('revenue', 'profit'):
                value = row['yoy'][key]
                if value is not None:
                    groups[row['industry'], key].append(value)
    for values in groups.values():
        values.sort()
    for row in rows:
        row['peers'] = {key: peer_stats(groups[row['industry'], key], row['yoy'][key] if row['industry'] else None)
                        for key in ('revenue', 'profit')}
        gap = row['peers']['revenue']['gap']
        if gap is not None and gap > 0:
            row['flags'].append('ahead')


def snapshot(db, position, today):
    histories = defaultdict(dict)
    query = FIELDS + JOIN + ' AND docs.year BETWEEN ? AND ?'
    for record in db.execute(query, (VERSION, today, (position - 6) // 4, position // 4)):
        number = index(record['year'], record['kind'])
        if position - 6 <= number <= position:
            histories[record['issuer'], record['org']][number] = dict(record)
    rows = [analyze(history, position) for history in histories.values() if position in history]
    compare(rows)
    return rows


def source_history(db, row, position, today):
    query = FIELDS + JOIN + ''' AND docs.issuer IN (SELECT issuer FROM market_facts WHERE document_id=?)
        AND (facts.issuer,facts.org) IN
        (SELECT issuer,org FROM market_facts WHERE document_id=? AND year=? AND kind=?)'''
    history = {}
    for item in db.execute(query, (VERSION, today, row['id'], row['id'], row['year'], row['kind'])):
        number = index(item['year'], item['kind'])
        if number <= position:
            history[number] = dict(item)
    results = []
    for number in range(position, min(history) - 1, -1):
        item = history.get(number)
        if not item:
            results.append({'period': period_key(number), 'missing': True})
            continue
        revisions = []
        for observed, replaced, raw in db.execute('''SELECT observed,replaced,snapshot FROM market_revisions
                WHERE issuer=? AND year=? AND kind=? ORDER BY rowid DESC LIMIT 5''', (item['issuer'], item['year'], item['kind'])):
            original = json.loads(raw)
            if original['org'] == item['org']:
                revisions.append(dict(observed=observed, replaced=replaced, document=original['document_id'],
                                      amounts={key: original[key] for key in (*FLOW, 'inventory', 'receivables')
                                               if original[key] != item[key]}))
        results.append(dict(period=period_key(number), url=item['url'], date=item['date'], notice=json.loads(item['notice']),
                            revisions=revisions, document=item['document_id'], industry=item['industry'],
                            quarter=quarterly(history, number), cumulative={key: item[key] for key in FLOW},
                            inventory=item['inventory'], receivables=item['receivables']))
    return results


def plan_basis(history, position):
    result = []
    for number in range(position - 3, position + 1):
        item = history.get(number, {})
        previous = history.get(number - 1, {}) if number % 4 else {}
        result.append(dict(period=period_key(number + 4), base_period=period_key(number),
                           document=item.get('document_id'), subtract=previous.get('document_id'),
                           industry=item.get('industry'), base=quarterly(history, number),
                           comparable=not previous or previous['industry'] == item.get('industry')))
    return result


def subsequent(history, position, current):
    rows = []
    for target in range(position + 1, position + 5):
        item = dict(period=period_key(target), status='pending')
        if target in history:
            following = analyze(history, target)
            previous = history.get(target - 1) if target % 4 else None
            same = (following['industrial'] == current['industrial'] and following['industry'] == current['industry']
                    and (not previous or previous['industry'] == current['industry']))
            item.update(status='ready' if same else 'scope', date=history[target]['date'], document=following['id'],
                        url=following['url'], notice=json.loads(history[target]['notice']),
                        quarter=following['quarter'] if same else None,
                        checks=quarter_checks(following['quarter'], following['base'], following['industrial']) if same else [])
        rows.append(item)
    return rows


def follow_up(catalog, code, period, *, online=False):
    position = int(period[:4]) * 4 + int(period[-1]) - 1
    target = position + 1
    result = dict(period=period_key(target), code=code, status='unavailable')
    today = datetime.now(CHINA).date().isoformat()
    with catalog.connection() as db:
        db.execute('BEGIN')
        anchor = db.execute(FIELDS + JOIN + ' AND docs.code=? AND docs.year=? AND docs.kind=?',
                            (VERSION, today, code, position // 4, KINDS[position % 4])).fetchall()
        if len(anchor) != 1:
            return result
        source = anchor[0]
        history = {}
        for item in db.execute(FIELDS + JOIN + ' AND docs.issuer=? AND facts.org=? AND docs.year BETWEEN ? AND ?',
                               (VERSION, today, source['issuer'], source['org'], (position - 5) // 4, (position + 4) // 4)):
            number = index(item['year'], item['kind'])
            if number <= position + 4:
                history[number] = dict(item)
        candidates = []
        if online:
            for record in db.execute('''SELECT * FROM periodic_disclosures WHERE issuer=? AND code=? AND date<=?
                                     AND year BETWEEN ? AND ?''', (source['issuer'], code, today, position // 4, position // 4 + 1)):
                number = index(record['year'], record['kind'])
                if position < number <= position + 4 and number not in history:
                    candidates.append((number, dict(record)))
    for number, record in candidates:
        day = f"{record['year']}-{END[record['kind']]}"
        codes = {record['code'], record['disclosed_code']}
        try:
            row, _ = match_statement(record, [read_table(table, day, codes=codes) for table in TABLES])
        except (ValueError, KeyError, TypeError, MarketUnavailable):
            result['partial'] = True
            continue
        if row and row['org'] == source['org']:
            with catalog.connection() as db:
                current = db.execute('SELECT document_id FROM periodic_disclosures WHERE issuer=? AND year=? AND kind=?',
                                     (record['issuer'], record['year'], record['kind'])).fetchone()
            if current and current[0] == record['document_id']:
                history[number] = record | row
    if candidates:
        with catalog.connection() as db:
            live = {index(item['year'], item['kind']): item['document_id'] for item in db.execute(
                'SELECT year,kind,document_id FROM periodic_disclosures WHERE issuer=?', (source['issuer'],))}
        if any(live.get(number) != row['document_id'] for number, row in history.items()):
            return result
    current = analyze(history, position)
    periods = subsequent(history, position, current)
    result.update(anchor=current['id'], original=quarter_checks(current['quarter'], current['base'], current['industrial']),
                  basis=plan_basis(history, position), periods=periods)
    return result | periods[0]


def screen(catalog, period='', q='', industry='', board='', signal='', order='code', page=1, code=''):
    today = datetime.now(CHINA).date().isoformat()
    with catalog.connection() as db:
        db.execute('BEGIN')
        batches = {index(year, kind): synced for year, kind, synced in db.execute(
            'SELECT year,kind,synced FROM market_batches WHERE version=?', (VERSION,))}
        periods = {index(year, kind): total for year, kind, total in db.execute(
            'SELECT year,kind,count(*) FROM periodic_disclosures WHERE date<=? GROUP BY year,kind', (today,))}
        number = int(period[:4]) * 4 + int(period[-1]) - 1 if period else max(batches or periods, default=0)
        rows = snapshot(db, number, today) if number in batches else []
        if code:
            selected = [row for row in rows if row['code'] == code]
            if len(selected) != 1:
                return None
            row = selected[0]
            peers = [other for other in rows if row['industry'] and other['industry'] == row['industry']
                     and other['code'] != code and other['quarter']['revenue'] is not None]
            revenue = row['quarter']['revenue']
            if revenue is not None:
                peers.sort(key=lambda peer: (abs(peer['quarter']['revenue'] - revenue), peer['code']))
            else:
                peers = []
            history = source_history(db, row, number, today)
            inputs = {number - offset: dict(item['cumulative'], document_id=item['document'], industry=item['industry'])
                      for offset, item in enumerate(history[:5]) if not item.get('missing')}
            return dict(row=row, samples=peers[:4], history=history, synced=batches[number],
                        basis=plan_basis(inputs, number),
                        review=review(row, history), breadth=peer_breadth(row, rows), comparison=comparisons(row, rows),
                        bridge=profit_bridge(row['quarter'], row['base']) if row['industrial'] else None)
        unmatched = gaps(db, number // 4, KINDS[number % 4]) if number and not industry and not signal else []
    meta = dict(period=period_key(number) if number else '', periods=[period_key(key) for key in sorted(periods, reverse=True)],
                catalog=periods.get(number, 0), matched=len(rows), single=sum(row['quarter']['revenue'] is not None for row in rows),
                synced=batches.get(number), industries=sorted({row['industry'] for row in rows if row['industry']}))
    query = search_text(q)
    initials = initials_query(q)
    missing = [dict(code=item['code'], name=item['name'], date=item['date'], url=item['url']) for item in unmatched
               if (not board or item['board'] == board) and (not query or query in item['code'] or query in search_text(item['name'])
                                                            or initials and initials in company_initials(item['name']))]
    meta.update(unmatched=missing[:30], unmatched_count=len(missing))
    rows = [row for row in rows if (not industry or industry == row['industry']) and (not board or board == row['board'])
            and (not signal or signal in row['flags']) and (not query or query in row['code'] or query in search_text(row['name'])
                                                         or (initials and initials in company_initials(row['name'])))]
    if order == 'code':
        rows.sort(key=lambda item: item['code'])
    else:
        def rank(item):
            value = item['peers']['revenue']['gap'] if order == 'gap' else item['yoy'][order]
            return value is None, -(value or 0), item['code']
        rows.sort(key=rank)
    return dict(meta, total=len(rows), rows=rows[(page - 1) * SIZE:page * SIZE], page=page, page_size=SIZE)
