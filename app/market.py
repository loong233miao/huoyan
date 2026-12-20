"""Public disclosure lookup and evidence-only listing risk triage."""

import html
import json
import re
import time
from datetime import date, datetime, timezone, timedelta
from decimal import Decimal, InvalidOperation
from threading import Lock
from urllib.parse import urlencode
from urllib.request import HTTPRedirectHandler, Request, build_opener

from app.core import UNITS
from app.company_search import company_initials, initials_query, search_text

DIRECTORY = "https://www.cninfo.com.cn/new/data/szse_stock.json"
QUERY = "https://www.cninfo.com.cn/new/hisAnnouncement/query"
PDF_BASE = "https://static.cninfo.com.cn/"
PDF_PATH = re.compile(r"finalpage/(\d{4}-\d{2}-\d{2})/(\d+)\.[Pp][Dd][Ff]")
ANNUAL = re.compile(r"(20\d{2})\s*年\s*年?度报告(?:全文)?(?:[（(](?:更正|更新|修订)(?:后|版|稿|后全文)?[）)])?$")
NOTICE = "公告结论只覆盖已查询区间，公告标题不等于实时证券状态；财务信号不等于触发 ST 或退市条款。不构成投资建议。"
CHINA = timezone(timedelta(hours=8))
YEARS = tuple(range(2023, datetime.now(CHINA).year))


class MarketUnavailable(Exception):
    pass


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def fetch(url, limit, fields=None):
    req = Request(url, data=urlencode(fields).encode() if fields is not None else None,
                  headers={"User-Agent": "Mozilla/5.0", "Referer": "https://www.cninfo.com.cn/"})
    try:
        with build_opener(NoRedirect).open(req, timeout=12) as response:
            data = response.read(limit + 1)
    except OSError as exc:
        raise MarketUnavailable("披露源暂不可用，请稍后重试。") from exc
    if len(data) > limit:
        raise MarketUnavailable("文件或响应超出当前处理上限，请使用官方原文链接。")
    return data


def payload(url, fields=None):
    try:
        value = json.loads(fetch(url, 8 * 1024 * 1024, fields))
    except ValueError as exc:
        raise MarketUnavailable("披露源返回格式异常。") from exc
    if not isinstance(value, dict):
        raise MarketUnavailable("披露源返回格式异常。")
    return value


def plain(text):
    return re.sub(r"<[^>]*>", "", html.unescape(str(text or ""))).strip()


def disclosure_row(raw):
    if not isinstance(raw, dict):
        return None
    path = raw.get("adjunctUrl") or ""
    match = PDF_PATH.fullmatch(path) if isinstance(path, str) else None
    if not match or not isinstance(raw.get("secCode"), str) or not re.fullmatch(r"\d{6}", raw["secCode"]):
        return None
    try:
        date.fromisoformat(match[1])
    except ValueError:
        return None
    return {"id": match[2], "title": plain(raw.get("announcementTitle"))[:240],
            "date": match[1], "url": PDF_BASE + path, "disclosed_code": raw["secCode"]}


def belongs(raw, stock):
    return raw.get("orgId") == stock["orgId"] and (
        raw.get("secCode") == stock["code"] or (
            stock["code"].startswith("92") and raw["secCode"].startswith(("43", "83", "87", "88"))))


def annual_title(title, name=''):
    text = re.sub(r'\s+', '', title)
    match = ANNUAL.search(text)
    if not match or '年年度报告' in match[0]:
        return match
    prefix = text[:match.start()].strip('：:')
    if re.search('关于|摘要|提示|审议|子公司|控股股东|参股|关联方|社会责任|审计|委员会|募集资金|独立董事|基金|债券|财务公司', prefix):
        return None
    short = re.sub(r'^(?:退市|\*?S?ST)', '', re.sub(r'\s+', '', name), flags=re.I)
    if not prefix or short and (prefix == short or short in prefix and prefix.endswith(('公司', '集团'))):
        return match


def annual_reports(stock, announcements):
    result = {}
    for raw in announcements:
        row = disclosure_row(raw)
        if not row or not belongs(raw, stock) or not (match := annual_title(row["title"], stock['name'])):
            continue
        year = int(match[1])
        if year not in YEARS or row["date"][:4] <= str(year) or row["date"] > datetime.now(CHINA).date().isoformat():
            continue
        prior = result.get(year)
        if not prior or (row["date"], int(row["id"])) > (prior["date"], int(prior["id"])):
            result[year] = row | {"year": year, "code": stock["code"], "name": stock["name"]}
    return sorted(result.values(), key=lambda row: -row["year"])


def download_annual(row):
    url = row["url"]
    match = PDF_PATH.fullmatch(url.removeprefix(PDF_BASE))
    if not url.startswith(PDF_BASE) or not match or match[2] != row["id"]:
        raise MarketUnavailable("年报原文地址校验失败。")
    return fetch(url, 32 * 1024 * 1024)


EVENT_LABELS = {
    "delisted": "终止上市／摘牌公告", "delist_decision": "终止上市决定公告",
    "delist_prior_notice": "终止上市事先告知", "delist_warning": "可能终止上市提示",
    "star_st_applied": "实施退市风险警示（*ST）公告", "st_applied": "实施其他风险警示（ST）公告",
    "warning_removed": "撤销风险警示公告", "star_st_warning": "可能实施退市风险警示",
    "st_warning": "可能实施其他风险警示", "pending": "申请、拟议或待核实",
}


def classify_title(title):
    title = re.sub(r"\s+", "", plain(title))
    if any(k in title for k in ("子公司", "参股公司", "关联公司", "被投资企业")):
        return "pending" if any(k in title for k in ("终止上市", "风险警示")) else None
    if any(k in title for k in ("更正", "核查意见", "法律意见书", "问询函", "复核", "撤回", "不予", "不实施", "不再", "取消")):
        return "pending" if any(k in title for k in ("终止上市", "风险警示")) else None
    if "终止上市" in title:
        if "事先告知" in title:
            return "delist_prior_notice"
        if any(k in title for k in ("可能", "风险提示", "或将", "尚未")):
            return "delist_warning"
        if any(k in title for k in ("申请", "拟", "撤回", "复核", "不予", "取消", "不同意")):
            return "pending"
        if "终止上市暨摘牌" in title or "终止上市并摘牌" in title:
            return "delisted"
        if re.search(r"收到.{0,16}终止上市决定", title):
            return "delist_decision"
        return "pending"
    if "风险警示" not in title:
        return None
    if any(k in title for k in ("申请", "拟", "尚未", "不予", "不实施", "无需", "相关事项")):
        return "pending"
    if any(k in title for k in ("可能", "风险提示", "提示性")):
        return "star_st_warning" if "退市风险警示" in title else "st_warning"
    if re.search(r"(?:继续|同时|被)实施退市风险警示|股票实施退市风险警示", title):
        return "star_st_applied"
    if re.search(r"(?:继续|同时|被)实施其他风险警示|股票实施其他风险警示", title):
        return "st_applied"
    if re.search(r"(?:股票|公司)撤销(?:其他|退市)?风险警示|撤销(?:其他|退市)?风险警示暨", title):
        return "warning_removed"
    return "pending"


def risk_assessment(events, coverage):
    """Summarize what official announcements actually say, not a probability or current status."""
    complete = {r['keyword'] for r in coverage if r['status'] == 'queried'}
    ordered = sorted(events, key=lambda r: (r['date'], int(r['id'])), reverse=True)

    def conclusion(keyword, label, confirmed, warnings):
        event = next((e for e in ordered if e['kind'] in confirmed), None)
        warning = next((e for e in ordered if e['kind'] in warnings), None)
        if event and warning and (warning['date'], int(warning['id'])) <= (event['date'], int(event['id'])):
            warning = None
        if event or warning:
            primary = event or warning
            return {'label': EVENT_LABELS[primary['kind']], 'event': primary, 'newer_warning': warning if event else None}
        if keyword not in complete:
            return {'label': f'{label}公告查询未完成', 'event': None}
        return {'label': f'查询区间内未查到明确的{label}公告', 'event': None}

    return {
        'st': conclusion('风险警示', 'ST／*ST', {'star_st_applied', 'st_applied', 'warning_removed'}, {'star_st_warning', 'st_warning'}),
        'delisting': conclusion('终止上市', '终止上市', {'delisted', 'delist_decision'}, {'delist_prior_notice', 'delist_warning'}),
    }


def report_signals(report):
    profile = report.get("profile") or {}
    interim = report.get('interim')
    code = (report.get('disclosure') or {}).get('code') or (interim or {}).get('code') or (profile.get('code') or {}).get('value')
    year = interim['year'] if interim else (profile.get('year') or {}).get('value') or (report.get('disclosure') or {}).get('year')
    scope = {1: '一季度', 2: '上半年', 3: '前三季度'}.get(interim['quarter'], '期内累计') if interim else '年报'
    result = {"year": year, "period": f"{year} 年{scope}" if year else "报告期未识别", "code": code, "signals": [],
              "checked": [], "unavailable": [], "financial_status": "insufficient", "notice": NOTICE}
    if report.get("synthetic"):
        return result
    facts = {f["id"]: f for f in (report.get("diagnosis") or {}).get("facts", [])}
    if interim:
        facts = {}
        for key, value in (interim['cumulative'] | {'equity': interim.get('balance', {}).get('equity')}).items():
            if value and value.get('sources'):
                facts[key] = value['sources'][0] | {'current': value['value'], 'unit': '元', 'yoy': value.get('yoy')}
    for key, label in (("profit", "归母净利润"), ("deducted_profit", "扣非归母净利润"),
                       ("cashflow", "经营现金流净额"), ("equity", "期末归母净资产")):
        f = facts.get(key) or {}
        try:
            n = Decimal(f["current"])
            if not n.is_finite() or not year or f.get("unit") not in UNITS or not f.get("evidence_id") or not f.get("page"):
                raise ValueError
        except (ValueError, InvalidOperation, TypeError, KeyError):
            result["unavailable"].append(label)
            continue
        fact = {"id": key, "label": label, "value": str(n), "unit": f["unit"], "page": f["page"], "evidence_id": f["evidence_id"]}
        result['checked'].append(fact)
        if n < 0:
            result['signals'].append(fact | {'label': label + '为负'})
        elif key == 'cashflow' and interim and not interim.get('risky') and f.get('yoy') is not None and Decimal(f['yoy']) <= -50:
            result['signals'].append(fact | {'id': 'cashflow_drop', 'label': label + f"同比 {f['yoy']}%（仍非负，不是 ST 条件）"})
    audit = profile.get("audit") or {}
    if audit.get("evidence_id") and audit.get("page") and audit.get("value") not in (None, "无保留意见", "标准的无保留意见"):
        result["signals"].append({"id": "audit", "label": "需复核审计意见", "value": audit["value"],
                                  "page": audit["page"], "evidence_id": audit["evidence_id"]})
    elif not all(audit.get(k) for k in ("value", "page", "evidence_id")):
        result["unavailable"].append("年度审计意见未核查" if interim else "未识别审计意见")
    else:
        result['checked'].append(audit | {'id': 'audit', 'label': '审计意见'})
    if result['signals']:
        result['financial_status'] = 'signals_found'
    elif result['checked']:
        result['financial_status'] = 'no_signal_in_checked_fields'
    if interim:
        result['unavailable'].append('季报、半年报不能替代年度审计，也不用于判定年度财务类退市条款。')
    result["unavailable"].extend(["交易价格、市值和成交量连续交易日条件未核查", "监管处罚、规范类及重大违法事项不能仅凭财报判断"])
    return result


class Market:
    def __init__(self):
        self.lock = Lock()
        self.directory_at = 0
        self.directory = {}
        self.cache = {}

    def stocks(self, q, page=1):
        with self.lock:
            if not self.directory or time.monotonic() - self.directory_at > 21600:
                data = payload(DIRECTORY).get("stockList")
                if not isinstance(data, list):
                    raise MarketUnavailable("证券目录暂不可用。")
                dual = {r.get("orgId") for r in data if isinstance(r, dict) and r.get("category") == "B股"}
                directory = {r["code"]: {"code": r["code"], "name": plain(r.get("zwjc"))[:50], "orgId": r["orgId"],
                                         "a_only": r["orgId"] not in dual if dual else None}
                             for r in data if isinstance(r, dict) and r.get("category") == "A股" and
                             isinstance(r.get("code"), str) and re.fullmatch(r"\d{6}", r["code"]) and
                             re.fullmatch(r"[A-Za-z0-9]+", str(r.get("orgId", "")))}
                if not directory:
                    raise MarketUnavailable("证券目录暂不可用。")
                self.directory, self.directory_at = directory, time.monotonic()
            q = search_text(q)
            initials = initials_query(q)
            matches = [s for s in self.directory.values() if q and (q in s["code"] or q in search_text(s["name"])
                       or (initials and company_initials(s["name"]).startswith(initials)))]
            matches.sort(key=lambda s: (s["code"] != q, not s["code"].startswith("92"), s["code"]))
            start = (page - 1) * 30
            entries = [{"code": s["code"], "name": s["name"]} for s in matches[start:start + 30]]
            return {"entries": entries, "matches": len(matches), "page": page, "page_size": 30,
                    "directory_count": len(self.directory), "years": YEARS}

    def company(self, code):
        self.stocks(code)
        return self.directory.get(code)

    def query(self, stock, start, end, *, keyword="", category="", refresh=False, max_pages=3):
        code = stock["code"]
        if code.startswith(("92", "43", "83", "87", "88")):
            column, plate = "bjse", "bj"
        elif code.startswith("6"):
            column, plate = "sse", "sh"
        else:
            column, plate = "szse", "sz"
        key = (code, start, end, keyword, category, max_pages)
        with self.lock:
            cached = self.cache.get(key)
            if not refresh and cached and time.monotonic() - cached[0] < 900:
                return cached[1]
            common = dict(stock=f'{code},{stock["orgId"]}', column=column, plate=plate, pageSize=30,
                          tabName="fulltext", category=category, searchkey=keyword,
                          seDate=f"{start}~{end}", isHLtitle="true", sortName="time", sortType="desc")
            rows = []
            for page in range(1, max_pages + 1):
                response = payload(QUERY, common | {"pageNum": page})
                if "announcements" not in response or not isinstance(response.get("totalAnnouncement"), int):
                    raise MarketUnavailable("公告查询响应不完整。")
                batch = response.get("announcements")
                if batch is None and response["totalAnnouncement"] == 0:
                    batch = []
                if not isinstance(batch, list):
                    raise MarketUnavailable("公告查询响应不完整。")
                rows.extend(batch)
                if len(rows) >= response["totalAnnouncement"]:
                    break
            result = (rows, len(rows) >= response["totalAnnouncement"])
            if len(self.cache) >= 256:
                self.cache.pop(next(iter(self.cache)))
            self.cache[key] = time.monotonic(), result
            return result

    def annual(self, stock, *, refresh=False):
        today = datetime.now(CHINA).date().isoformat()
        rows, complete = self.query(stock, "2024-01-01", today, category="category_ndbg_szsh;", refresh=refresh)
        return annual_reports(stock, rows), complete

    def risk(self, stock):
        today = datetime.now(CHINA).date()
        start = today - timedelta(days=730)
        events, coverage = {}, []
        for term in ("风险警示", "终止上市"):
            try:
                rows, complete = self.query(stock, start.isoformat(), today.isoformat(), keyword=term)
                coverage.append({"keyword": term, "status": "queried" if complete else "partial"})
            except MarketUnavailable:
                coverage.append({"keyword": term, "status": "unavailable"})
                continue
            for r in rows:
                row = disclosure_row(r)
                if row and belongs(r, stock) and row["date"] <= today.isoformat() and (kind := classify_title(row["title"])):
                    events[row["id"]] = row | {"kind": kind, "label": EVENT_LABELS[kind]}
        ordered = sorted(events.values(), key=lambda row: (row["date"], int(row["id"])), reverse=True)
        return {"code": stock["code"], "name": stock["name"], "from": start.isoformat(),
                "as_of": today.isoformat(), "coverage": coverage, "events": ordered[:16],
                "total_events": len(ordered), "assessment": risk_assessment(ordered, coverage), "notice": NOTICE}
