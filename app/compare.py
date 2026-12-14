"""Side-by-side comparison of analyzed reports. Uses stored facts only; missing stays missing."""

from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

from app.core import UNITS

ROWS = (
    ("revenue", "营业收入", "亿元", "fact"), ("revenue_growth", "营收同比", "%", "growth:revenue"),
    ("profit", "归母净利润", "亿元", "fact"), ("profit_growth", "归母净利润同比", "%", "growth:profit"),
    ("deducted_profit", "扣非归母净利润", "亿元", "fact"), ("cashflow", "经营现金流净额", "亿元", "fact"),
    ("gross_margin", "毛利率", "%", "indicator"), ("attributable_margin", "归母净利率", "%", "indicator"),
    ("expense_ratio", "期间费用率", "%", "indicator"), ("cash_conversion", "经营现金流 / 合并净利润", "%", "indicator"),
    ("receivables_share", "期末应收 / 全年收入", "%", "indicator"), ("inventory_share", "期末存货 / 全年收入", "%", "indicator"),
    ("rd_ratio", "研发投入占营收", "%", "disclosure"), ("top5_customers", "前五名客户占比", "%", "disclosure"),
    ("employees", "在职员工", "人", "disclosure"),
)


def _q(value):
    return str(value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


def _yuan(fact, side="current"):
    try:
        return Decimal(fact[side]) * UNITS[fact["unit"]] if fact and fact.get(side) is not None else None
    except (InvalidOperation, KeyError, TypeError):
        return None


def _cell(report, key, kind):
    d = report.get("diagnosis") or {}
    facts = {f["id"]: f for f in d.get("facts", [])}
    if kind == "fact":
        f = facts.get(key)
        v = _yuan(f)
        return None if v is None else {"value": _q(v / UNITS["亿元"]), "page": f.get("page"), "evidence_id": f.get("evidence_id")}
    if kind.startswith("growth:"):
        f = facts.get(kind.split(":")[1])
        c, p = _yuan(f), _yuan(f, "previous")
        if c is None or p is None or p <= 0 or f.get("disclosed_not_applicable"):
            return None
        return {"value": _q((c / p - 1) * 100), "page": f.get("page"), "evidence_id": f.get("evidence_id")}
    if kind == "indicator":
        m = next((i for i in d.get("indicators", []) if i["id"] == key), None)
        return {"value": m["current"], "page": None, "evidence_id": None} if m and m.get("current") is not None else None
    item = next((x for x in (report.get("profile") or {}).get("disclosures", []) if x["id"] == key), None)
    return {"value": item["value"], "page": item.get("page"), "evidence_id": item.get("evidence_id")} if item else None


def _title(report):
    p = report.get("profile") or {}
    name = (p.get("short_name") or {}).get("value") or report.get("name", "")
    year = (p.get("year") or {}).get("value")
    return name, year


def compare(reports):
    def key(r):
        name, year = _title(r)
        return (name, year or "")
    reports = sorted(reports, key=key)
    heads = []
    for r in reports:
        name, year = _title(r)
        heads.append({"id": r["id"], "name": name, "year": year, "file": r.get("name"),
                      "attention_count": (r.get("diagnosis") or {}).get("attention_count")})
    rows = [{"id": rid, "label": label, "unit": unit, "values": [_cell(r, rid, kind) for r in reports]}
            for rid, label, unit, kind in ROWS]
    return {"reports": heads, "rows": rows,
            "notice": "仅并列各报告已自动提取的数值；空格表示未提取，不代表为零。不同公司口径、会计政策与业务结构未做调整，不构成排名或投资建议。"}
