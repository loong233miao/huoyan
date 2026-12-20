"""Persistent, paged index of public A-share periodic filings."""

import json
import re
import sqlite3
from contextlib import closing, contextmanager
from datetime import date, datetime, timedelta

from app.company_search import company_initials, initials_query, search_text
from app.market import ANNUAL, CHINA, DIRECTORY, QUERY, YEARS, annual_title, disclosure_row, payload, plain

KINDS = {"annual": "ndbg", "q1": "yjdbg", "h1": "bndbg", "q3": "sjdbg"}
INTERIM_END = {"q1": "03-31", "h1": "06-30", "q3": "09-30"}
INTERIM_TITLE = re.compile(r"(20\d{2})年?((?:第?[一1三3](?:季度报告|季报))|半年度报告|半年报)"
                           r"(?:全文)?(?:[（(](?:更正|更新|修订)(?:后|版|稿|后全文)?[）)])?$")


def calendar_windows(today, kind="annual"):
    start = date(min(YEARS) + (kind == "annual"), 1, 1)
    while start <= today:
        following = date(start.year + (start.month == 12), start.month % 12 + 1, 1)
        end = min(following - timedelta(days=1), today)
        yield start, end
        start = following


def exchange(code):
    return "sh" if code.startswith("6") else "bj" if code.startswith(("43", "83", "87", "88", "92")) else "sz"


def stock_directory():
    return {r["orgId"]: {"code": r["code"], "name": plain(r.get("zwjc"))}
            for r in sorted(payload(DIRECTORY)["stockList"], key=lambda r: str(r.get("code", "")))
            if r.get("category") == "A股" and r.get("orgId") and r.get("code")}


def issuer_name(name):
    return re.sub(r'^(?:退市|\*?S?ST)', '', re.sub(r'\s+', '', name).replace('＊', '*'), flags=re.I)


def matches_prefix(prefix, names):
    name = issuer_name(prefix)
    if not name or re.search('关于|参股|子公司|关联方|控股股东|转发|披露|提示|审议|摘要|意见', name):
        return False
    for candidate in names:
        short = issuer_name(candidate)
        if short and (name == short or (len(short) >= 2 and short in name and
                                        re.fullmatch(r'[\w（）()]{2,45}(?:公司|集团)', name))):
            return True
    return False


def scan_window(start, end, plate="", fetch=None, *, kind="annual"):
    fetch = fetch or (lambda fields: payload(QUERY, fields))
    filters = dict(stock="", column={"bj": "bjse", "sh": "sse"}.get(plate, "szse"), plate=plate,
                   pageSize=30, tabName="fulltext", category=f"category_{KINDS[kind]}_szsh;", searchkey="",
                   seDate=f"{start}~{end}", isHLtitle="false", sortName="announcementId", sortType="desc")
    first = fetch(filters | {"pageNum": 1})
    limit = first.get("totalAnnouncement")
    if not isinstance(limit, int) or limit < 0:
        raise RuntimeError("invalid disclosure count")
    if limit > 2400:
        if start == end:
            if not plate:
                return [row for board in ("sh", "sz", "bj") for row in scan_window(start, end, board, fetch, kind=kind)]
            raise RuntimeError("upstream pagination limit")
        middle = start + (end - start) // 2
        return scan_window(start, middle, plate, fetch, kind=kind) + scan_window(middle + timedelta(days=1), end, plate, fetch, kind=kind)
    seen = {}
    for page in range(1, (limit + 29) // 30 + 1):
        data = first if page == 1 else fetch(filters | {"pageNum": page})
        rows = data.get("announcements")
        if not isinstance(rows, list) or data.get("totalAnnouncement") != limit or len(rows) != min(30, limit - (page - 1) * 30):
            raise RuntimeError("unstable upstream pagination")
        for row in rows:
            key = (row.get("announcementId") or row.get("adjunctUrl"), row.get("orgId"), row.get("secCode"))
            if not key[0] or key in seen:
                raise RuntimeError("repeated upstream pagination row")
            seen[key] = row
    return list(seen.values())


class Catalog:
    def __init__(self, path):
        self.path = path
        with self.connection() as db:
            db.executescript("""
                PRAGMA journal_mode = WAL;
                CREATE TABLE IF NOT EXISTS annual (
                    issuer TEXT NOT NULL, year INT NOT NULL, code TEXT NOT NULL, disclosed_code TEXT NOT NULL,
                    name TEXT NOT NULL, board TEXT NOT NULL, date TEXT NOT NULL, document_id TEXT NOT NULL,
                    title TEXT NOT NULL, url TEXT NOT NULL, PRIMARY KEY (issuer, year));
                CREATE TABLE IF NOT EXISTS annual_versions (
                    issuer TEXT NOT NULL, year INT NOT NULL, code TEXT NOT NULL, disclosed_code TEXT NOT NULL,
                    name TEXT NOT NULL, board TEXT NOT NULL, date TEXT NOT NULL, document_id TEXT NOT NULL,
                    title TEXT NOT NULL, url TEXT NOT NULL, PRIMARY KEY (issuer, year, document_id));
                CREATE INDEX IF NOT EXISTS annual_versions_asof ON annual_versions(issuer,date,year);
                CREATE INDEX IF NOT EXISTS annual_recent ON annual(year, date DESC, document_id DESC);
                CREATE TABLE IF NOT EXISTS interim_disclosures (
                    issuer TEXT NOT NULL, year INT NOT NULL, code TEXT NOT NULL, disclosed_code TEXT NOT NULL,
                    name TEXT NOT NULL, board TEXT NOT NULL, date TEXT NOT NULL, document_id TEXT NOT NULL,
                    title TEXT NOT NULL, url TEXT NOT NULL, kind TEXT NOT NULL, PRIMARY KEY (issuer, year, kind));
                CREATE INDEX IF NOT EXISTS interim_document ON interim_disclosures(document_id);
                CREATE INDEX IF NOT EXISTS interim_search ON interim_disclosures(kind, year, date DESC);
                CREATE INDEX IF NOT EXISTS interim_company ON interim_disclosures(code, year);
                CREATE TABLE IF NOT EXISTS interim_trend_bases (
                    document_id TEXT PRIMARY KEY, parser TEXT NOT NULL, amounts TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS chain_snapshots (
                    document_id TEXT PRIMARY KEY, parser TEXT NOT NULL, metrics TEXT NOT NULL);
                CREATE VIEW IF NOT EXISTS periodic_disclosures AS
                    SELECT annual.*, 'annual' AS kind FROM annual UNION ALL SELECT * FROM interim_disclosures;
                CREATE TABLE IF NOT EXISTS windows (name TEXT PRIMARY KEY, finished TEXT NOT NULL);
            """)
            db.execute('INSERT OR IGNORE INTO annual_versions SELECT * FROM annual')

    @contextmanager
    def connection(self):
        with closing(sqlite3.connect(self.path, timeout=10)) as db, db:
            db.row_factory = sqlite3.Row
            db.create_function('company_initials', 1, company_initials, deterministic=True)
            yield db

    def windows(self, kind="annual"):
        with self.connection() as db:
            rows = db.execute("SELECT name, finished FROM windows WHERE name LIKE ?", (f"{kind}:%" if kind != "annual" else "20%",))
            return {r[0].split(":", 1)[-1]: r[1] for r in rows}

    def save(self, window, rows, directory, *, kind="annual"):
        result = []
        today = datetime.now(CHINA).date().isoformat()
        aliases = {}
        if kind != 'annual':
            with self.connection() as db:
                for prior in db.execute('SELECT issuer,code,title FROM annual'):
                    title = re.sub(r'\s+', '', prior['title'])
                    if match := ANNUAL.search(title):
                        prefix = title[:match.start()].rstrip('：:').removeprefix(prior['code']).lstrip('：:')
                        if prefix:
                            aliases.setdefault((prior['issuer'], prior['code']), set()).add(prefix)
        for raw in rows:
            row = disclosure_row(raw)
            if not row:
                continue
            title = re.sub(r"\s+", "", row["title"])
            match = annual_title(row['title'], plain(raw.get('secName'))) if kind == 'annual' else INTERIM_TITLE.search(title)
            if not match:
                continue
            year = int(match[1])
            if kind != "annual":
                actual = "h1" if match[2].startswith("半") else "q1" if any(n in match[2] for n in ("一", "1")) else "q3"
                if actual != kind:
                    continue
            issuer, code = raw.get("orgId"), row["disclosed_code"]
            stock = directory.get(issuer, {})
            if not isinstance(issuer, str) or not issuer:
                continue
            if kind != "annual" and match.start():
                prefix = title[:match.start()].rstrip("：:")
                names = [plain(raw.get('secName')), stock.get('name') or '']
                if not matches_prefix(prefix.removeprefix(code).lstrip('：:'), names + list(aliases.get((issuer, code), ()))):
                    continue
            if year < min(YEARS) or not code.startswith(("00", "30", "60", "68", "43", "83", "87", "88", "92")):
                continue
            after = f"{year}-{INTERIM_END.get(kind, '12-31')}"
            if (kind == "annual" and year not in YEARS) or row["date"] <= after or row["date"] > today:
                continue
            resolved = stock.get("code", code)
            if resolved != code and not (code.startswith(("43", "83", "87", "88")) and resolved.startswith("92")):
                resolved = code
            name = stock.get("name") if resolved == stock.get("code") else None
            name = (name or plain(raw.get("secName")) or f"证券 {code}")[:50]
            result.append((issuer, year, resolved, code, name, exchange(resolved), row["date"], row["id"], row["title"], row["url"]))
        table = "annual" if kind == "annual" else "interim_disclosures"
        fields = "issuer,year" if kind == "annual" else "issuer,year,kind"
        if kind != "annual":
            result = [r + (kind,) for r in result]
            if window is not None:
                window = f"{kind}:{window}"
        placeholders = ",".join("?" for _ in range(10 + (kind != "annual")))
        with self.connection() as db:
            if kind == 'annual':
                db.execute('INSERT OR IGNORE INTO annual_versions SELECT * FROM annual')
            db.executemany(f"""INSERT INTO {table} VALUES ({placeholders}) ON CONFLICT({fields}) DO UPDATE SET
                code=excluded.code, disclosed_code=excluded.disclosed_code, name=excluded.name, board=excluded.board,
                date=excluded.date, document_id=excluded.document_id, title=excluded.title, url=excluded.url
                WHERE (excluded.date, CAST(excluded.document_id AS INTEGER)) >= ({table}.date, CAST({table}.document_id AS INTEGER))""", result)
            if kind == 'annual':
                db.executemany('INSERT OR IGNORE INTO annual_versions VALUES (?,?,?,?,?,?,?,?,?,?)', result)
            if window is not None:
                db.execute("INSERT OR REPLACE INTO windows VALUES (?,?)", (window, datetime.now(CHINA).isoformat(timespec="seconds")))
        return len(result)

    def list(self, q, year, board, page, size, *, kind="annual"):
        where, args = ["1=1"], []
        if kind in ("annual", "q1", "h1", "q3"):
            where.append("kind=?")
            args.append(kind)
        elif kind == "quarter":
            where.append("kind IN ('q1','q3')")
        if q := search_text(q):
            matches = ["instr(lower(name), ?)", "instr(code, ?)", "instr(disclosed_code, ?)"]
            args += [q] * len(matches)
            if initials := initials_query(q):
                matches.append("instr(company_initials(name), ?)")
                args.append(initials)
            where.append("(" + " OR ".join(matches) + ")")
        for column, value in (("year", year), ("board", board)):
            if value:
                where.append(f"{column}=?")
                args.append(value)
        predicate = " AND ".join(where)
        with self.connection() as db:
            total = db.execute(f"SELECT count(*) FROM periodic_disclosures WHERE {predicate}", args).fetchone()[0]
            rows = db.execute(f"""SELECT document_id AS id, year, code, disclosed_code, name, board, date, title, url, kind
                FROM periodic_disclosures WHERE {predicate} ORDER BY year DESC, date DESC, document_id DESC, code, issuer LIMIT ? OFFSET ?""",
                              args + [size, (page - 1) * size]).fetchall()
            counts = dict(db.execute(f"SELECT year,count(*) FROM periodic_disclosures WHERE {predicate} GROUP BY year", args))
        kinds = (kind,) if kind in KINDS else ("q1", "q3") if kind == "quarter" else tuple(KINDS)
        windows = {k: self.windows(k) for k in kinds}
        recent = max((stamp for w in windows.values() for stamp in w.values()), default=None)
        today = datetime.now(CHINA).date()
        return {"rows": [dict(r) for r in rows], "page": page, "page_size": size, "total": total,
                "counts": counts, "updated_at": recent,
                "complete": all(all(f"{a}~{b}" in windows[k] for a, b in calendar_windows(today, k)) for k in kinds)}

    def record(self, document_id):
        with self.connection() as db:
            row = db.execute("SELECT *, document_id AS id FROM interim_disclosures WHERE document_id=?", (document_id,)).fetchone()
        return dict(row) if row else None

    def companions(self, code, year):
        with self.connection() as db:
            rows = db.execute("SELECT *, document_id AS id FROM interim_disclosures WHERE code=? AND year=? ORDER BY kind", (code, year))
            return [dict(r) for r in rows]

    def cached_trend_period(self, document_id, parser):
        with self.connection() as db:
            row = db.execute('SELECT amounts FROM interim_trend_bases WHERE document_id=? AND parser=?',
                             (document_id, parser)).fetchone()
        return json.loads(row[0]) if row else None

    def cache_trend_period(self, document_id, parser, period):
        data = {field: period[field] for field in ('code', 'year', 'quarter', 'half_year', 'risky')}
        for scope in ('direct', 'cumulative'):
            data[scope] = {key: {'value': item['value'], 'sources': [{'page': item['sources'][0]['page']}]}
                           for key, item in period[scope].items() if item.get('sources')}
        with self.connection() as db:
            db.execute('INSERT OR REPLACE INTO interim_trend_bases(document_id,parser,amounts) VALUES(?,?,?)',
                       (document_id, parser, json.dumps(data)))

    def chain_snapshot(self, document_id, parser):
        with self.connection() as db:
            row = db.execute('SELECT metrics FROM chain_snapshots WHERE document_id=? AND parser=?',
                             (document_id, parser)).fetchone()
        return json.loads(row[0]) if row else None

    def save_chain_snapshot(self, document_id, parser, metrics):
        with self.connection() as db:
            db.execute('INSERT OR REPLACE INTO chain_snapshots VALUES(?,?,?)',
                       (document_id, parser, json.dumps(metrics, allow_nan=False)))

    def company_filings(self, code, since):
        with self.connection() as db:
            rows = db.execute("SELECT *, document_id AS id FROM periodic_disclosures "
                              "WHERE (code=? OR disclosed_code=?) AND year>=?", (code, code, since)).fetchall()
        return [dict(r) for r in rows]
