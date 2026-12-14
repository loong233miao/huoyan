"""Profit-to-cash bridge from the cash-flow supplementary table (将净利润调节为经营活动现金流量).

Rows are matched by known labels in whitespace-free text so wrapped labels and page breaks survive.
A row with a single number cannot reveal its column; such rows are placed only when exactly one
placement makes both periods reconcile. Anything ambiguous or unbalanced is reported, never forced.
"""

import itertools
import re
from decimal import Decimal, InvalidOperation

from app.automatic import CELL, compact_with_positions
from app.core import UNITS, number

VERSION = "cash-bridge-v1"
HEADING = "将净利润调节为经营活动现金流量"
TOTAL = "经营活动产生的现金流量净额"
TOLERANCE = Decimal("1.00")  # yuan; covers per-row rounding in published tables
# (id, label, compact start key, group)
ROWS = (
    ("net_profit", "净利润", "净利润", "start"),
    ("impairment", "资产减值准备", "资产减值准备", "noncash"),
    ("credit_loss", "信用减值损失", "信用减值损失", "noncash"),
    ("depreciation", "固定资产等折旧", "固定资产折旧", "noncash"),
    ("rou_depreciation", "使用权资产折旧", "使用权资产折旧", "noncash"),
    ("amortization", "无形资产摊销", "无形资产摊销", "noncash"),
    ("prepaid_amortization", "长期待摊费用摊销", "长期待摊费用摊销", "noncash"),
    ("disposal_loss", "处置长期资产损失", "处置固定资产", "nonoperating"),
    ("scrap_loss", "固定资产报废损失", "固定资产报废损失", "nonoperating"),
    ("fair_value_loss", "公允价值变动损失", "公允价值变动损失", "nonoperating"),
    ("finance_cost", "财务费用", "财务费用", "nonoperating"),
    ("investment_loss", "投资损失", "投资损失", "nonoperating"),
    ("deferred_tax_asset", "递延所得税资产减少", "递延所得税资产减少", "tax"),
    ("deferred_tax_liability", "递延所得税负债增加", "递延所得税负债增加", "tax"),
    ("inventory", "存货的减少", "存货的减少", "working_capital"),
    ("receivables", "经营性应收项目的减少", "经营性应收项目的减少", "working_capital"),
    ("payables", "经营性应付项目的增加", "经营性应付项目的增加", "working_capital"),
    ("other", "其他", "其他", "other"),
)
GROUPS = {"noncash": "非现金费用加回", "nonoperating": "投融资类损益剔除", "tax": "递延所得税",
          "working_capital": "营运资金变动", "other": "其他"}
NOTICE = ("现金流量表补充资料自动解析，未经人工确认；勾稽平衡只说明表内加总成立，不说明数字真实或经营质量好坏，"
          "不构成审计意见或投资建议。")


def _money(raw, unit):
    return number(raw) * UNITS[unit]


def _fmt(value):
    return str(value.quantize(Decimal("0.01")))


def _missing(reason):
    return {"version": VERSION, "status": "missing", "reason": reason, "rows": [], "notice": NOTICE}


def _window(report, index, heading_end_page_text):
    """Join the heading page tail with up to two following pages, keeping a page index per char."""
    evidence = report["evidence"]
    chars, pages, ids = [], [], []
    for offset, e in enumerate(evidence[index:index + 3]):
        text, _ = compact_with_positions(e["text"])
        if offset == 0:
            text = heading_end_page_text
        chars.append(text)
        pages += [e["page"]] * len(text)
        ids += [e["id"]] * len(text)
        if TOTAL in text:
            break
    return "".join(chars), pages, ids


def _parse(report, index):
    e = report["evidence"][index]
    text, _ = compact_with_positions(e["text"])
    at = text.find(HEADING)
    supplement = text.rfind("现金流量表补充资料", 0, at)
    if supplement < 0 or at - supplement > 400:
        return None
    unit = re.search(r"单位[:：](元|万元|亿元)", text[supplement:at])
    if not unit:
        return {"error": "补充资料未标明人民币元/万元/亿元，未猜测单位。", "page": e["page"]}
    unit = unit.group(1)
    joined, pages, ids = _window(report, index, text[at + len(HEADING):])
    end = joined.find(TOTAL)
    if end < 0:
        return {"error": "在后续两页内未找到“经营活动产生的现金流量净额”行，表格不完整。", "page": e["page"]}
    # Locate each known label in order; a label must appear after the previous one and before the total.
    found, cursor = [], 0
    for rid, label, key, group in ROWS:
        pos = joined.find(key, cursor, end)
        if pos < 0 or (rid == "net_profit" and pos != 0 and not re.fullmatch(r"[\d．.、]*", joined[:pos])):
            if rid == "net_profit":
                return {"error": "补充资料首行不是“净利润”，未自动解析。", "page": e["page"]}
            continue
        found.append((rid, label, group, pos))
        cursor = pos + len(key)
    total_tail = joined[end + len(TOTAL):]
    total_cells = [m.group() for m in CELL.finditer(total_tail[:60]) if not m.group().endswith(("%", "％"))][:2]
    bounds = [p for *_, p in found] + [end]
    rows = []
    for i, (rid, label, group, pos) in enumerate(found):
        segment = joined[pos:bounds[i + 1]]
        cells = [m for m in CELL.finditer(segment) if not m.group().endswith(("%", "％"))]
        if len(cells) > 2:
            return {"error": f"“{label}”行出现 {len(cells)} 个数字，列结构不支持。", "page": e["page"]}
        page = pages[pos + cells[0].start()] if cells else pages[pos]
        rows.append({"id": rid, "label": label, "group": group, "raw": [c.group() for c in cells],
                     "page": page, "evidence_id": ids[pos + cells[0].start()] if cells else ids[pos]})
    if len(total_cells) != 2:
        return {"error": "经营活动现金流量净额行未识别到两期数字。", "page": e["page"]}
    return {"unit": unit, "rows": rows, "total_raw": total_cells, "page": e["page"], "evidence_id": e["id"],
            "total_page": pages[end], "total_evidence_id": ids[end]}


def _reconcile(parsed):
    unit = parsed["unit"]
    rows = parsed["rows"]
    if not rows or rows[0]["id"] != "net_profit" or len(rows[0]["raw"]) != 2:
        return None, "净利润行未识别到两期数字。"
    total = [_money(v, unit) for v in parsed["total_raw"]]
    singles = [r for r in rows if len(r["raw"]) == 1]
    if len(singles) > 4:
        return None, "单值行过多，无法唯一确定列归属。"
    solutions = []
    for placement in itertools.product((0, 1), repeat=len(singles)):
        side = {id(r): s for r, s in zip(singles, placement)}
        sums = [Decimal(0), Decimal(0)]
        for r in rows:
            if len(r["raw"]) == 2:
                sums[0] += _money(r["raw"][0], unit)
                sums[1] += _money(r["raw"][1], unit)
            elif len(r["raw"]) == 1:
                sums[side[id(r)]] += _money(r["raw"][0], unit)
        diffs = [total[k] - sums[k] for k in (0, 1)]
        solutions.append((placement, diffs, all(abs(d) <= TOLERANCE * UNITS[unit] / UNITS["元"] for d in diffs)))
    balanced = [s for s in solutions if s[2]]
    if len(balanced) == 1:
        return (balanced[0], total, singles), None
    if len(balanced) > 1:
        return None, "单值行有多种列归属都能勾稽平衡，未自动选择。"
    best = min(solutions, key=lambda s: abs(s[1][0]) + abs(s[1][1]))
    return (best + ("unbalanced",), total, singles), "勾稽不平"


def build_bridge(report, consolidated_profit=None, statement_cashflow=None):
    """Return the bridge dict. consolidated_profit / statement_cashflow are (current, previous) Decimals in yuan."""
    candidates = []
    for index, e in enumerate(report.get("evidence", [])):
        if HEADING in compact_with_positions(e["text"])[0]:
            parsed = _parse(report, index)
            if parsed:
                candidates.append(parsed)
    if not candidates:
        return _missing("未找到现金流量表补充资料“将净利润调节为经营活动现金流量”。")
    good = [c for c in candidates if "error" not in c]
    if not good:
        return _missing(candidates[0]["error"] + f"（第 {candidates[0]['page']} 页）")
    if len(good) > 1 and consolidated_profit:
        # Consolidated and parent tables may both exist; keep the one matching the consolidated income statement.
        good = [c for c in good if _money(c["rows"][0]["raw"][0], c["unit"]) == consolidated_profit[0]] or good
    if len(good) > 1:
        return _missing("找到多张补充资料表且无法与合并利润表唯一对应，未自动选择。")
    parsed = good[0]
    result, problem = _reconcile(parsed)
    if result is None:
        return _missing(problem + f"（第 {parsed['page']} 页）")
    (placement, diffs, *_), total, singles = result
    side = {id(r): s for r, s in zip(singles, placement)}
    unit = parsed["unit"]
    rows = []
    for r in parsed["rows"]:
        values = [None, None]
        if len(r["raw"]) == 2:
            values = [_money(v, unit) for v in r["raw"]]
        elif len(r["raw"]) == 1:
            values[side[id(r)]] = _money(r["raw"][0], unit)
        rows.append({"id": r["id"], "label": r["label"], "group": r["group"],
                     "current": _fmt(values[0]) if values[0] is not None else None,
                     "previous": _fmt(values[1]) if values[1] is not None else None,
                     "raw": r["raw"], "page": r["page"], "evidence_id": r["evidence_id"],
                     "column_by": "reconciliation" if len(r["raw"]) == 1 else "columns" if r["raw"] else "blank"})
    balanced = problem is None
    get = lambda rid, k: next((Decimal(r[k]) for r in rows if r["id"] == rid and r[k] is not None), Decimal(0))
    groups = []
    for key, label in GROUPS.items():
        members = [r for r in rows if r["group"] == key]
        if members:
            groups.append({"id": key, "label": label,
                           "current": _fmt(sum((get(r["id"], "current") for r in members), Decimal(0))),
                           "previous": _fmt(sum((get(r["id"], "previous") for r in members), Decimal(0)))})
    net = [get("net_profit", "current"), get("net_profit", "previous")]
    checks = []
    if consolidated_profit:
        checks.append({"label": "首行净利润 = 合并利润表净利润", "ok": [net[0], net[1]] == list(consolidated_profit)})
    if statement_cashflow:
        checks.append({"label": "末行 = 主要指标表经营现金流净额", "ok": total == list(statement_cashflow)})
    checks.insert(0, {"label": "净利润 + 各调节项 = 经营现金流净额（两期）", "ok": balanced})
    return {"version": VERSION, "status": "balanced" if balanced else "unbalanced", "unit": "元", "source_unit": unit,
            "page": parsed["page"], "evidence_id": parsed["evidence_id"], "rows": rows, "groups": groups,
            "net_profit": {"current": _fmt(net[0]), "previous": _fmt(net[1])},
            "total": {"current": _fmt(total[0]), "previous": _fmt(total[1]),
                      "page": parsed["total_page"], "evidence_id": parsed["total_evidence_id"]},
            "residual": {"current": _fmt(diffs[0]), "previous": _fmt(diffs[1])}, "checks": checks,
            "insights": insights(rows, net, total) if balanced else [],
            "reason": None if balanced else "表内加总与经营现金流净额不一致，可能是提取漏行或版式不支持；已停止解读。",
            "notice": NOTICE}


def insights(rows, net, total):
    """Mechanism-level observations with explicit formulas. These are readings of the table, not causes."""
    value = {r["id"]: Decimal(r["current"]) if r["current"] is not None else Decimal(0) for r in rows}
    out = []
    yi = lambda v: f"{v / Decimal(100000000):.2f} 亿元"
    if net[0] > 0:
        ratio = total[0] / net[0] * 100
        out.append({"id": "conversion", "tone": "attention" if ratio < 80 else "calm",
                    "title": f"每 1 元净利润，带来 {ratio / 100:.2f} 元经营现金",
                    "body": f"经营现金流净额 {yi(total[0])} ÷ 净利润 {yi(net[0])} = {ratio:.1f}%。",
                    "formula": "经营活动现金流量净额 ÷ 净利润"})
    wc = value.get("inventory", 0) + value.get("receivables", 0)
    pay = value.get("payables", 0)
    if wc < 0 and net[0] > 0:
        share = -wc / net[0] * 100
        out.append({"id": "occupied", "tone": "attention" if share >= 30 else "calm",
                    "title": f"存货与应收占用 {yi(-wc)}",
                    "body": f"存货变动 {yi(value.get('inventory', 0))}，经营性应收变动 {yi(value.get('receivables', 0))}；"
                            f"合计相当于净利润的 {share:.1f}%。备货扩张、信用期变化或回款放缓都会表现为占用，需结合附注区分。",
                    "formula": "−(存货的减少 + 经营性应收项目的减少) ÷ 净利润"})
        if pay > 0:
            cover = pay / -wc * 100
            out.append({"id": "supplier", "tone": "attention" if cover >= 80 else "calm",
                        "title": f"经营性应付增加 {yi(pay)}，抵消了 {cover:.0f}% 的占用",
                        "body": "上游账期与预收款为扩张提供了资金。若应付增加主要来自账期拉长，现金表现对供应链条件更敏感；"
                                "也可能只是采购规模同步扩大，需查应付账款与合同负债附注。",
                        "formula": "经营性应付项目的增加 ÷ −(存货 + 经营性应收变动)"})
    noncash = sum((value.get(r["id"], 0) for r in rows if r["group"] == "noncash"), Decimal(0))
    if noncash > 0 and net[0] > 0:
        out.append({"id": "noncash", "tone": "calm", "title": f"折旧、摊销与减值加回 {yi(noncash)}",
                    "body": f"这些费用减少了利润但没有流出现金，约为净利润的 {noncash / net[0] * 100:.1f}%。"
                            "减值准备占比较高时，应查减值对象与计提依据。",
                    "formula": "非现金费用加回合计 ÷ 净利润"})
    return out


def summary(bridge):
    if not bridge or bridge.get("status") != "balanced":
        return {"status": (bridge or {}).get("status", "missing")}
    return {"status": "balanced", "net_profit": bridge["net_profit"], "total": bridge["total"],
            "groups": bridge["groups"]}
