"""Local, public-only snapshots of the three statements, keyed to catalog versions."""

import json
import math
import re
from datetime import date, datetime
from time import sleep
from urllib.parse import urlencode

from app.catalog import INTERIM_END
from app.market import CHINA, MarketUnavailable, payload


VERSION = 'eastmoney-statements-2'
END = {**INTERIM_END, 'annual': '12-31'}
KINDS = tuple(END)
TABLES = {
    'INCOME': {'revenue': 'TOTAL_OPERATE_INCOME', 'profit': 'PARENT_NETPROFIT', 'core': 'DEDUCT_PARENT_NETPROFIT'},
    'CASHFLOW': {'cash': 'NETCASH_OPERATE', 'capex': 'CONSTRUCT_LONG_ASSET'},
    'BALANCE': {'inventory': 'INVENTORY', 'receivables': 'ACCOUNTS_RECE'},
}
BASE = 'https://datacenter-web.eastmoney.com/api/data/v1/get?'
PAGE = 500


def prepare(catalog):
    with catalog.connection() as db:
        db.executescript('''
            CREATE TABLE IF NOT EXISTS market_facts (
                document_id TEXT NOT NULL, issuer TEXT NOT NULL, year INTEGER NOT NULL, kind TEXT NOT NULL,
                org TEXT NOT NULL, industry TEXT, notice TEXT NOT NULL, version TEXT NOT NULL,
                revenue REAL, profit REAL, core REAL, cash REAL, capex REAL, inventory REAL, receivables REAL,
                PRIMARY KEY (issuer, year, kind));
            CREATE TABLE IF NOT EXISTS market_batches (
                year INTEGER NOT NULL, kind TEXT NOT NULL, version TEXT NOT NULL, synced TEXT NOT NULL,
                PRIMARY KEY (year, kind));
            CREATE TABLE IF NOT EXISTS market_revisions (
                issuer TEXT NOT NULL, year INTEGER NOT NULL, kind TEXT NOT NULL,
                observed TEXT NOT NULL, replaced TEXT NOT NULL, snapshot TEXT NOT NULL);
            CREATE INDEX IF NOT EXISTS revision_period ON market_revisions(issuer,year,kind);
        ''')


def matched_filing(catalog, identity, disclosure):
    code, year, kind = identity
    if not code or not year or kind not in KINDS:
        return None
    with catalog.connection() as db:
        rows = db.execute('''SELECT facts.*,docs.code,docs.date,docs.url FROM periodic_disclosures AS docs
            CROSS JOIN market_facts AS facts USING (issuer,year,kind,document_id)
            WHERE docs.year=? AND docs.kind=? AND (docs.code=? OR docs.disclosed_code=?)
            AND docs.date<=? AND facts.version=?''', (year, kind, code, code, datetime.now(CHINA).date().isoformat(), VERSION)).fetchall()
    if len(rows) == 1:
        row = dict(rows[0])
        row['same_document'] = row['document_id'] == (disclosure or {}).get('id')
        return row


def archive_changes(db, saved, year, kind, stamp):
    current = {row['issuer']: row for row in saved}
    changed = []
    for row in db.execute('''SELECT facts.*,batches.synced FROM market_facts AS facts JOIN market_batches AS batches
                            USING(year,kind,version) WHERE year=? AND kind=?''', (year, kind)):
        prior = dict(row)
        observed = prior.pop('synced')
        if current.get(row['issuer']) != prior:
            changed.append((row['issuer'], year, kind, observed, stamp, json.dumps(prior, ensure_ascii=False)))
    db.executemany('INSERT INTO market_revisions VALUES (?,?,?,?,?,?)', changed)


def read_table(table, period, fetch=payload, pause=sleep, *, codes=None):
    columns = ['SECURITY_CODE', 'ORG_CODE', 'INDUSTRY_NAME', 'REPORT_DATE', 'NOTICE_DATE', *TABLES[table].values()]
    params = dict(reportName=f'RPT_DMSK_FN_{table}', columns=','.join(columns), sortColumns='SECURITY_CODE',
                  sortTypes='1', filter=f"(REPORT_DATE='{period}')", pageSize=PAGE, source='WEB', client='WEB')
    if codes is not None:
        if not 1 <= len(codes) <= 100 or not all(re.fullmatch('[0-9]{6}', code) for code in codes):
            raise ValueError('补查代码异常')
        params['filter'] += '(SECURITY_CODE in (' + ','.join(f'"{code}"' for code in sorted(codes)) + '))'
    result = {}
    count = None
    last = ''
    today = datetime.now(CHINA).date().isoformat()
    for page in range(1, 41):
        url = BASE + urlencode(dict(params, pageNumber=page))
        for delay in (0.25, 2, 5):
            pause(delay)
            try:
                response = fetch(url)
                if codes and response.get('success') is False and response.get('code') == 9201:
                    return {}
                reply = response.get('result') or {}
                break
            except MarketUnavailable:
                if delay == 5:
                    raise
        if count is None:
            count = reply.get('count')
        rows = reply.get('data')
        if (not isinstance(count, int) or not 0 < count <= 40 * PAGE or reply.get('count') != count
                or not isinstance(rows, list) or len(rows) != min(PAGE, count - len(result))):
            raise ValueError(f'{table} 第 {page} 页不完整')
        for row in rows:
            code = row['SECURITY_CODE']
            if not re.fullmatch('[0-9]{6}', code) or code <= last or row['REPORT_DATE'][:10] != period or (codes and code not in codes):
                raise ValueError(f'{table} 第 {page} 页代码、顺序或报告期异常')
            last = code
            notice = date.fromisoformat(row['NOTICE_DATE'][:10]).isoformat()
            if not period < notice <= today or not row['ORG_CODE']:
                raise ValueError(f'{table} 日期或主体异常')
            numbers = {key: row[field] for key, field in TABLES[table].items()}
            if any(type(value) not in (int, float) or not math.isfinite(value) or abs(value) > 1e18
                   for value in numbers.values() if value is not None):
                raise ValueError(f'{table} 金额格式异常')
            result[code] = (str(row['ORG_CODE']), notice, row['INDUSTRY_NAME'], numbers)
        if len(result) == count:
            return result
    raise ValueError('超过分页上限')


def match_statement(filing, sources):
    codes = {filing['code'], filing['disclosed_code']}
    candidates = [code for code in codes if all(code in source for source in sources)]
    if len(candidates) != 1:
        return None, '三表代码未唯一匹配'
    parts = [source[candidates[0]] for source in sources]
    org, _, industry, _ = parts[0]
    if any(part[0] != org or part[2] != industry for part in parts):
        return None, '主体或行业冲突'
    if any(part[1] < filing['date'] for part in parts):
        return None, '早于公告版本'
    values = {key: value for part in parts for key, value in part[3].items()}
    if values['revenue'] is None or values['profit'] is None:
        return None, '核心项缺失'
    notice = json.dumps({table: part[1] for table, part in zip(TABLES, parts)})
    return dict(values, document_id=filing['document_id'], issuer=filing['issuer'], year=filing['year'],
                kind=filing['kind'], org=org, notice=notice, industry=industry, version=VERSION), '匹配'


INSERT = '''INSERT INTO market_facts VALUES (:document_id,:issuer,:year,:kind,:org,:industry,:notice,
          :version,:revenue,:profit,:core,:cash,:capex,:inventory,:receivables)'''


def gaps(db, year, kind):
    return db.execute('''SELECT docs.* FROM periodic_disclosures docs LEFT JOIN market_facts facts
        ON docs.issuer=facts.issuer AND docs.year=facts.year AND docs.kind=facts.kind
        AND docs.document_id=facts.document_id AND facts.version=?
        WHERE docs.year=? AND docs.kind=? AND docs.date<=? AND facts.issuer IS NULL ORDER BY docs.code''',
                      (VERSION, year, kind, datetime.now(CHINA).date().isoformat())).fetchall()


def retry_gaps(catalog, year, kind, reader=read_table):
    from collections import Counter

    counts = Counter()
    with catalog.connection() as db:
        missing = gaps(db, year, kind)
        if not db.execute('SELECT 1 FROM market_batches WHERE year=? AND kind=? AND version=?', (year, kind, VERSION)).fetchone():
            raise ValueError('该期须先执行全量同步')
    for offset in range(0, len(missing), 50):
        batch = missing[offset:offset + 50]
        codes = {item[field] for item in batch for field in ('code', 'disclosed_code')}
        sources = [reader(table, f'{year}-{END[kind]}', codes=codes) for table in TABLES]
        with catalog.connection() as db:
            db.execute('BEGIN IMMEDIATE')
            pending = {item['issuer']: item for item in gaps(db, year, kind)}
            for item in batch:
                row, reason = match_statement(item, sources)
                if pending.get(item['issuer']) != item:
                    reason = '目录已变化'
                elif row:
                    old = db.execute('SELECT 1 FROM market_facts WHERE issuer=? AND year=? AND kind=?', (item['issuer'], year, kind)).fetchone()
                    if old:
                        reason = '存在历史版本，需全量同步'
                    else:
                        db.execute(INSERT, row)
                counts[reason] += 1
    return dict(counts)


def refresh(catalog, year, kind, reader=read_table):
    period = f'{year}-{END[kind]}'
    sources = [reader(table, period) for table in TABLES]
    stamp = datetime.now(CHINA).isoformat(timespec='seconds')
    with catalog.connection() as db:
        db.execute('BEGIN IMMEDIATE')
        filings = db.execute('SELECT * FROM periodic_disclosures WHERE year=? AND kind=?', (year, kind)).fetchall()
        saved = []
        for filing in filings:
            row, _ = match_statement(filing, sources)
            if row:
                saved.append(row)
        old = db.execute('SELECT COUNT(*) FROM market_facts WHERE year=? AND kind=?', (year, kind)).fetchone()[0]
        if not saved or len(saved) < max(old * 0.95, len(filings) * 0.5):
            raise ValueError(f'未匹配目录或覆盖异常下降：{len(saved)}/{len(filings)}，保留上次快照')
        archive_changes(db, saved, year, kind, stamp)
        db.execute('DELETE FROM market_facts WHERE year=? AND kind=?', (year, kind))
        db.executemany(INSERT, saved)
        db.execute('INSERT OR REPLACE INTO market_batches VALUES (?,?,?,?)', (year, kind, VERSION, stamp))
    return len(saved), len(filings)
