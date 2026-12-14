"""Change ledger: compare a report with the same company's prior-year report already in the library.

Only reports whose stock code is identified and whose years are consecutive are paired. Comparative
figures that differ from what the prior report originally published are surfaced as possible
restatements or scope changes; we never decide which number is right.
"""

from decimal import Decimal, InvalidOperation

from app.core import UNITS

VERSION = "change-ledger-v1"
RESTATE = (("revenue", "营业收入"), ("profit", "归母净利润"), ("deducted_profit", "扣非归母净利润"),
           ("cashflow", "经营现金流净额"), ("cost", "营业成本"), ("receivables", "应收账款"), ("inventory", "存货"))
TREND = (("revenue", "营业收入"), ("profit", "归母净利润"), ("deducted_profit", "扣非归母净利润"), ("cashflow", "经营现金流净额"))
SERIES = (("gross_margin", "毛利率"), ("attributable_margin", "归母净利率"), ("expense_ratio", "期间费用率"),
          ("receivables_share", "期末应收 / 收入"), ("inventory_share", "期末存货 / 收入"))
MOVES = {("observed", "attention"): "new", ("attention", "observed"): "resolved", ("attention", "attention"): "persisting",
         ("observed", "observed"): "calm"}
MOVE_LABELS = {"new": "新出现", "resolved": "已消退", "persisting": "持续存在", "calm": "两年均未触发", "unknown": "无法比较"}
NOTICE = "跨期比较只使用资料库中已保存的报告；比较期数字与上年原披露不一致时仅提示，可能是追溯调整、会计政策或合并范围变化，未判断孰对孰错。"


def _identity(report):
    if report.get("interim"):
        return None, None
    p = report.get("profile") or {}
    source = report.get("disclosure") or {}
    code = source.get("code") or (p.get("code") or {}).get("value")
    year = source.get("year") or (p.get("year") or {}).get("value")
    return code, int(year) if year and str(year).isdigit() else None


def _yuan(fact, side):
    try:
        return Decimal(fact[side]) * UNITS[fact["unit"]] if fact and fact.get(side) is not None else None
    except (InvalidOperation, KeyError, TypeError):
        return None


def _q(value):
    return str(value.quantize(Decimal("0.01")))


def _growth(c, p):
    return (c / p - 1) * 100 if c is not None and p is not None and p > 0 else None


def find_prior(report, others):
    code, year = _identity(report)
    if not code or not year:
        return None, "未识别本报告的证券代码或年度，无法匹配上年报告。"
    matches = [o for o in others if o.get("id") != report.get("id") and _identity(o) == (code, year - 1) and o.get("diagnosis")]
    if len(matches) > 1:
        return None, f"资料库中有多份 {code} 的 {year - 1} 年报告，未自动选择。"
    if not matches:
        return None, f"资料库中暂无 {code} 的 {year - 1} 年年报；上传后即可自动生成变化账本。"
    return matches[0], None


def changes(report, others):
    prior, reason = find_prior(report, others)
    if not report.get("diagnosis"):
        return {"version": VERSION, "status": "none", "reason": "本报告尚未生成经营诊断。"}
    if not prior:
        return {"version": VERSION, "status": "none", "reason": reason}
    code, year = _identity(report)
    now_f = {f["id"]: f for f in report["diagnosis"]["facts"]}
    old_f = {f["id"]: f for f in prior["diagnosis"]["facts"]}
    restatements = []
    for key, label in RESTATE:
        reported, comparative = _yuan(old_f.get(key), "current"), _yuan(now_f.get(key), "previous")
        if reported is None or comparative is None:
            continue
        diff = comparative - reported
        restatements.append({"id": key, "label": label, "reported": _q(reported), "comparative": _q(comparative),
                             "diff": _q(diff), "same": abs(diff) < 1,
                             "reported_page": old_f[key].get("page"), "comparative_page": now_f[key].get("page"),
                             "reported_evidence_id": old_f[key].get("evidence_id"),
                             "comparative_evidence_id": now_f[key].get("evidence_id")})
    trend = []
    for key, label in TREND:
        a, b = now_f.get(key) or {}, old_f.get(key) or {}
        g_now = None if a.get("disclosed_not_applicable") else _growth(_yuan(a, "current"), _yuan(a, "previous"))
        g_old = None if b.get("disclosed_not_applicable") else _growth(_yuan(b, "current"), _yuan(b, "previous"))
        delta = g_now - g_old if g_now is not None and g_old is not None else None
        trend.append({"id": key, "label": label, "growth": _q(g_now) if g_now is not None else None,
                      "prior_growth": _q(g_old) if g_old is not None else None,
                      "change_pp": _q(delta) if delta is not None else None,
                      "direction": None if delta is None else "accelerating" if delta > 0 else "decelerating" if delta < 0 else "flat"})
    now_i = {i["id"]: i for i in report["diagnosis"]["indicators"]}
    old_i = {i["id"]: i for i in prior["diagnosis"]["indicators"]}
    series = []
    for key, label in SERIES:
        a, b = old_i.get(key) or {}, now_i.get(key) or {}
        # Three points: two years ago (from the prior report), last year and this year (from this report).
        points = [{"year": year - 2, "value": a.get("previous")}, {"year": year - 1, "value": b.get("previous") or a.get("current")},
                  {"year": year, "value": b.get("current")}]
        series.append({"id": key, "label": label, "points": points})
    old_cards = {c["id"]: c for c in prior["diagnosis"]["cards"]}
    signals = []
    for card in report["diagnosis"]["cards"]:
        before = (old_cards.get(card["id"]) or {}).get("status", "insufficient")
        move = MOVES.get((before, card["status"]), "unknown")
        signals.append({"id": card["id"], "title": card["title"], "before": before, "after": card["status"],
                        "move": move, "move_label": MOVE_LABELS[move]})
    bridges = {}
    for side, r in (("prior", prior), ("current", report)):
        b = r.get("bridge") or {}
        if b.get("status") == "balanced" and Decimal(b["net_profit"]["current"]) > 0:
            bridges[side] = _q(Decimal(b["total"]["current"]) / Decimal(b["net_profit"]["current"]) * 100)
    pname = (prior.get("profile") or {}).get("short_name") or {}
    return {"version": VERSION, "status": "ready", "code": code, "year": year, "prior_year": year - 1,
            "prior": {"id": prior["id"], "name": pname.get("value") or prior.get("name")},
            "restatements": restatements, "restated_count": sum(not r["same"] for r in restatements),
            "trend": trend, "series": series, "signals": signals,
            "cash_conversion": bridges, "notice": NOTICE}
