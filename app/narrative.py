"""Plain-language layer on top of the rule engine.

explanations(): find management's own "主要系…" explanations in the report and test them against the extracted numbers.
brief():        a one-paragraph conclusion where every sentence carries a provenance tag.
questions():    follow-up questions for management, each grounded in a computed number.
Nothing here predicts prices, assigns blame or invents figures; missing data is said out loud.
"""
import re
from decimal import Decimal, InvalidOperation

from app.core import UNITS

VERSION = "narrative-v1"
CJK = "\u4e00-\u9fff"
TAGS = ("原文", "计算", "规则", "缺失", "研判")
ITEMS = (  # (id, label in the report, kind)
    ("receivables", "应收账款", "balance"), ("inventory", "存货", "balance"),
    ("revenue", "营业收入", "flow"), ("cost", "营业成本", "flow"),
    ("selling", "销售费用", "flow"), ("administrative", "管理费用", "flow"), ("research", "研发费用", "flow"),
    ("financial", "财务费用", "financial"), ("cashflow", "经营活动产生的现金流量净额", "flow"),
    ("gross_margin", "毛利率", "ratio"),
)
NAMES = {"revenue": "营业收入", "profit": "归母净利润", "deducted_profit": "扣非归母净利润", "cashflow": "经营现金流净额",
         "receivables": "应收账款", "inventory": "存货", "cost": "营业成本", "selling": "销售费用", "administrative": "管理费用",
         "research": "研发费用", "financial": "财务费用", "gross_margin": "毛利率", "total_profit": "合并净利润"}
GAP = r"[\s\d,.%％\-−+()（）]*(?:(?:较上年同期|较上年|比上年|同比|本期|报告期)?(?:有所)?(?:增加|减少|上升|下降|增长|提升|下滑|变动)?[\s\d,.%％\-−+()（）]*)"
BECAUSE = r"主要(?:系|是|由于|因为|原因(?:是|系|为)?)[:：]?"
UP = re.compile(r"增加|增长|上升|提升|提高|扩大|加大")
DOWN = re.compile(r"减少|下降|下滑|降低|收窄")
REVENUE_CAUSE = re.compile(r"(?:营业收入|收入|销售|业务|销量)[^，。]{0,6}(?:增长|增加|扩大|上升)")
NOTICE = "管理层解释取自年报原文，火眼只核对它与数据的方向和幅度是否吻合，不判断解释真假。"


def _norm(text):
    text = text.replace("\n", "")
    text = re.sub(rf"(?<=[{CJK}，、；：%）)])\s+(?=[{CJK}（(])", "", text)
    return re.sub(r"\s+", " ", text)


def _yuan(fact, side="current"):
    try:
        return Decimal(fact[side]) * UNITS[fact["unit"]] if fact and fact.get(side) not in (None, "") else None
    except (InvalidOperation, KeyError, TypeError):
        return None


def _growth(fact):
    if (fact or {}).get("disclosed_not_applicable"):
        return None
    c, p = _yuan(fact), _yuan(fact, "previous")
    return (c / p - 1) * 100 if c is not None and p is not None and p > 0 else None


def _f(value):
    return f"{value:.2f}"


def _pct(value):
    return f"{'+' if value >= 0 else ''}{value:.2f}%"


def money(value):
    if value is None:
        return "未提取"
    if abs(value) >= 100000000:
        return f"{value / 100000000:.2f} 亿元"
    if abs(value) >= 10000:
        return f"{value / 10000:.2f} 万元"
    return f"{value:.2f} 元"


def cash_ratio(report, side="current"):
    b = report.get("bridge") or {}
    try:
        net, total = Decimal(b["net_profit"][side]), Decimal(b["total"][side])
    except (KeyError, TypeError, InvalidOperation):
        return None
    return total / net if b.get("status") == "balanced" and net > 0 else None


def line(text, tag, page=None, evidence_id=None):
    assert tag in TAGS
    return {"text": text, "tag": tag, "page": page, "evidence_id": evidence_id}


def _short(title):
    return (title or "").split(" · ")[0]


def _judge(kind, item, said, reason, facts, indicators):
    """Compare the direction/size management describes with the extracted numbers."""
    revenue_g = _growth(facts.get("revenue"))
    if kind == "ratio":
        change = (indicators.get(item) or {}).get("change_pp")
        if change is None:
            return "unverifiable", "未提取到两期毛利率，无法核对。"
        change = Decimal(change)
        stated = "up" if UP.search(said) else "down" if DOWN.search(said) else None
        if stated is None:
            return "unverifiable", f"毛利率变化 {change:+.2f} 个百分点；原文没有写明方向。"
        ok = (change > 0) == (stated == "up")
        return ("consistent" if ok else "contradicted"), f"毛利率实际变化 {change:+.2f} 个百分点，与原文所述方向{'一致' if ok else '相反'}。"
    fact = facts.get(item)
    c, p = _yuan(fact), _yuan(fact, "previous")
    if c is None or p is None:
        return "unverifiable", f"未提取到{NAMES[item]}的两期数据，无法核对。"
    if kind == "financial":
        # 汇兑收益增加 / 利息收入增加 lower the expense; 汇兑损失 / 利息支出增加 raise it.
        lowers = re.search(r"(?:汇兑收益|利息收入)[^，。]{0,4}增加|(?:汇兑损失|利息支出|利息费用)[^，。]{0,4}减少", reason)
        raises = re.search(r"(?:汇兑损失|利息支出|利息费用)[^，。]{0,4}增加|(?:汇兑收益|利息收入)[^，。]{0,4}减少", reason)
        if not (lowers or raises):
            return "unverifiable", f"财务费用 {money(p)} → {money(c)}；原因无法用两期数据核对。"
        ok = (c < p) if lowers else (c > p)
        return ("consistent" if ok else "contradicted"), f"财务费用 {money(p)} → {money(c)}，与“{(lowers or raises).group()}”的方向{'一致' if ok else '相反'}。"
    g = _growth(fact)
    if g is None:
        return "unverifiable", "基期为零或负数，不计算同比。"
    if kind == "balance" and REVENUE_CAUSE.search(reason) and revenue_g is not None:
        gap = g - revenue_g
        detail = f"{NAMES[item]}同比 {_pct(g)}，营业收入同比 {_pct(revenue_g)}"
        if gap >= 10:
            return "partial", f"{detail}，{NAMES[item]}比收入多增长 {_f(gap)} 个百分点；“收入增长”只能解释其中一部分，余下差额原文未说明。"
        return "consistent", f"{detail}，两者增速差 {_f(gap)} 个百分点，与“随收入增长”的说法基本吻合。"
    stated = "up" if UP.search(said) else "down" if DOWN.search(said) else None
    if stated is None:
        return "unverifiable", f"{NAMES[item]}同比 {_pct(g)}；原文没有写明方向。"
    ok = (g > 0) == (stated == "up")
    return ("consistent" if ok else "contradicted"), f"{NAMES[item]}同比 {_pct(g)}，与原文所述方向{'一致' if ok else '相反'}。"


def explanations(report):
    d = report.get("diagnosis") or {}
    facts = {f["id"]: f for f in d.get("facts", [])}
    indicators = {i["id"]: i for i in d.get("indicators", [])}
    found = {}
    for e in report.get("evidence") or []:
        if e.get("method") == "ocr":
            continue
        text = _norm(e.get("text") or "")
        for item, label, kind in ITEMS:
            if item in found:
                continue
            m = re.search(rf"(?<![{CJK}]){re.escape(label)}({GAP}){BECAUSE}([^。；]{{4,120}})[。；]", text)
            if not m:
                continue
            reason = m.group(2).strip("，, ")
            verdict, detail = _judge(kind, item, m.group(1) + reason, reason, facts, indicators)
            found[item] = {"id": item, "label": NAMES[item], "reason": reason, "page": e.get("page"), "evidence_id": e.get("id"),
                           "verdict": verdict, "detail": detail}
    order = [i for i, *_ in ITEMS]
    return sorted(found.values(), key=lambda x: order.index(x["id"]))


def brief(report, expl):
    d = report.get("diagnosis")
    if not d:
        return {"version": VERSION, "headline": "", "sentences": []}
    facts = {f["id"]: f for f in d.get("facts", [])}
    cards = d.get("cards", [])
    out = []
    rev, prof = facts.get("revenue"), facts.get("profit")
    rg, pg = _growth(rev), _growth(prof)
    if _yuan(rev) is not None and _yuan(prof) is not None:
        out.append(line(f"营业收入 {money(_yuan(rev))}" + (f"（同比 {_pct(rg)}）" if rg is not None else "") +
                        f"，归母净利润 {money(_yuan(prof))}" + (f"（同比 {_pct(pg)}）" if pg is not None else "") + "。",
                        "计算", rev.get("page"), rev.get("evidence_id")))
    ratio, prev = cash_ratio(report), cash_ratio(report, "previous")
    b = report.get("bridge") or {}
    if ratio is not None:
        out.append(line(f"每 1 元净利润带来 {_f(ratio)} 元经营现金" + (f"（上期 {_f(prev)} 元）" if prev is not None else "") + "，来自勾稽平衡的现金流量表补充资料。",
                        "计算", b.get("page"), b.get("evidence_id")))
    attention = [c for c in cards if c.get("status") == "attention"]
    if attention:
        out.append(line(f"{len(cards)} 个经营主题中 {len(attention)} 个触发关注：{'、'.join(_short(c['title']) for c in attention)}。", "规则"))
    elif cards:
        out.append(line(f"{len(cards)} 个经营主题均未触发关注规则；这不代表没有经营风险。", "规则"))
    for e in [x for x in expl if x["verdict"] in ("partial", "contradicted")][:2]:
        out.append(line(f"年报把{e['label']}变化解释为“{e['reason'][:40]}{'…' if len(e['reason']) > 40 else ''}”；{e['detail']}",
                        "原文", e["page"], e["evidence_id"]))
    missing = [NAMES.get(f["id"], f.get("label")) for f in d.get("facts", []) if f.get("current") in (None, "") and f["id"] in NAMES]
    if missing:
        out.append(line(f"未提取到：{'、'.join(missing)}；涉及这些数据的判断暂不作出。", "缺失"))
    # Headline: the single most useful reading, in plain words.
    parts = []
    if rg is not None and pg is not None:
        pace = "高速增长" if rg >= 30 else "增长" if rg > 0 else "收入下滑"
        follow = "利润增速更快" if pg > rg else "利润没有跟上收入" if pg < rg - 10 else "利润大体同步"
        parts.append(f"{pace}（收入 {_pct(rg)}），{follow}")
    if ratio is not None:
        parts.append(f"利润转成现金{'偏弱' if ratio < Decimal('0.8') else '尚可' if ratio < 1 else '充足'}，每 1 元利润带来 {_f(ratio)} 元经营现金")
    if attention:
        parts.append(f"{len(attention)} 个主题需要关注")
    headline = "；".join(parts) + "。" if parts else "已提取的数据不足以形成结论，请查看缺失项。"
    return {"version": VERSION, "headline": headline, "sentences": out,
            "notice": "每句话标注来源类型：原文＝年报原话，计算＝程序复算，规则＝阈值判断，缺失＝未提取。不预测股价。"}


def questions(report, expl):
    d = report.get("diagnosis") or {}
    facts = {f["id"]: f for f in d.get("facts", [])}
    status = {c["id"]: c.get("status") for c in d.get("cards", [])}
    ex = {e["id"]: e for e in expl}
    rg = _growth(facts.get("revenue"))
    out = []
    ratio = cash_ratio(report)
    b = report.get("bridge") or {}
    if ratio is not None and (status.get("cash") == "attention" or ratio < Decimal("0.8")):
        out.append({"topic": "cash", "question": "净利润与经营现金流之间的差额，存货、应收和应付各贡献多少？这部分资金预计何时回流？",
                    "basis": f"每 1 元净利润只带来 {_f(ratio)} 元经营现金（补充资料第 {b.get('page')} 页，两期勾稽平衡）。",
                    "page": b.get("page"), "evidence_id": b.get("evidence_id")})
    for item, ask in (("receivables", "应收账款增速明显快于收入：信用期是否放宽？前五名客户应收的账龄和期后回款情况如何？"),
                      ("inventory", "存货增速明显快于收入：原材料、在产品、库存商品各占多少？对应在手订单覆盖多少，跌价准备是否同步计提？")):
        g, e = _growth(facts.get(item)), ex.get(item)
        if g is None or rg is None:
            continue
        if status.get(item) == "attention" or (e and e["verdict"] == "partial"):
            basis = f"{NAMES[item]}同比 {_pct(g)}，营业收入同比 {_pct(rg)}，差 {_f(g - rg)} 个百分点。"
            if e:
                basis += f"年报解释为“{e['reason'][:30]}…”，只覆盖与收入同步的部分。" if e["verdict"] == "partial" else f"年报解释为“{e['reason'][:30]}…”。"
            out.append({"topic": item, "question": ask, "basis": basis, "page": facts[item].get("page"), "evidence_id": facts[item].get("evidence_id")})
    if status.get("nonrecurring") == "attention":
        pg, dg = _growth(facts.get("profit")), _growth(facts.get("deducted_profit"))
        if pg is not None and dg is not None:
            out.append({"topic": "nonrecurring", "question": "归母与扣非利润增速拉开差距：非经常性损益主要来自哪些项目？明年是否还会出现？",
                        "basis": f"归母净利润同比 {_pct(pg)}，扣非归母净利润同比 {_pct(dg)}。",
                        "page": facts["profit"].get("page"), "evidence_id": facts["profit"].get("evidence_id")})
    if status.get("margin") == "attention":
        gm = next((i for i in d.get("indicators", []) if i["id"] == "gross_margin"), None)
        if gm and gm.get("change_pp") is not None:
            out.append({"topic": "margin", "question": "毛利率下降同时费用率上升：价格、成本和产品结构各影响多少？哪些产品线压力最大？",
                        "basis": f"毛利率 {gm['previous']}% → {gm['current']}%。", "page": None, "evidence_id": None})
    for e in expl:
        if e["verdict"] == "contradicted":
            out.append({"topic": "explain-" + e["id"], "question": f"年报对{e['label']}变化的文字解释与数据方向不一致，能否说明口径？",
                        "basis": e["detail"], "page": e["page"], "evidence_id": e["evidence_id"]})
    return out


def narrative(report):
    expl = explanations(report)
    return {"version": VERSION, "brief": brief(report, expl), "explanations": expl, "questions": questions(report, expl), "notice": NOTICE}
