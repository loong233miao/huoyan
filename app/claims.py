"""Claim check (观点验真): split a pasted opinion into checkable facts and inferential leaps.

Purely rule-based: keyword dictionaries, explicit thresholds and the report's extracted facts.
It never says whether an opinion is "right"; it says which parts the annual report supports,
contradicts or cannot speak to, and what evidence would be needed for the rest.
"""

import re
from decimal import Decimal, InvalidOperation

from app.core import UNITS

VERSION = "claim-check-v1"
NOTICE = "规则引擎逐句匹配，不是大模型理解；只核对年报中已自动提取的数据，不评价观点对错，不预测股价，不构成投资建议。"
METRICS = (
    ("deducted_profit", "扣非归母净利润", ("扣非",), "fact"),
    ("gross_margin", "毛利率", ("毛利率", "毛利"), "indicator"),
    ("expense_ratio", "期间费用率", ("费用率", "费用"), "indicator"),
    ("cashflow", "经营现金流净额", ("经营现金流", "经营性现金流", "现金流", "现金"), "fact"),
    ("receivables", "应收账款", ("应收",), "fact"),
    ("inventory", "存货", ("存货", "库存"), "fact"),
    ("profit", "归母净利润", ("归母净利润", "净利润", "利润", "盈利", "净利"), "fact"),
    ("revenue", "营业收入", ("营业收入", "营收", "收入", "销售额", "销量"), "fact"),
)
CARD_FOR = {"revenue": "growth", "profit": "growth", "deducted_profit": "nonrecurring", "cashflow": "cash",
            "receivables": "receivables", "inventory": "inventory", "gross_margin": "margin", "expense_ratio": "margin"}
NEG = r"(?:没有|没|未|不|并未|并没有|无)"
UP = r"(?:增长|增加|上升|提升|提高|上涨|大增|暴增|猛增|翻倍|改善|好转|走高|扩大|跟上|跟得上|涨)"
DOWN = r"(?:下降|减少|下滑|下跌|降低|萎缩|恶化|走低|收窄|缩水|跌|亏损|转负)"
FLAT = r"(?:持平|不变|稳定|停滞|原地踏步)"
STRONG = r"(?:大幅|大增|暴增|猛增|翻倍|显著|明显|剧烈|大涨|飙升)"
LOW = r"(?:低于|少于|小于|不及|跟不上|赶不上|没跟上|慢于|落后于|远低于|远少于)"
HIGH = r"(?:高于|多于|大于|超过|快于|跑赢|远高于|远超)"
INFER = re.compile(r"说明|意味着|所以|因此|预示|表明|证明|可见|看出|代表|导致|迹象|恐怕|必将|即将|→")
SPLIT = re.compile(r"[，,；;。！!？?\n]|但是|然而|可是|而且|同时|并且|(?<![不])但")
LEAPS = (
    ("market", r"股价|涨停|跌停|见顶|顶部|底部|周期|拐点|末期|投资|值得|买入|卖出|抄底|逃顶|目标价|估值|要跌|要涨|下跌|上涨空间",
     "从财务数据跳到股价或周期位置",
     "年报只有年度、两期的会计数据，没有估值、市场预期、行业供需和季度变化；不能据此推出股价方向或周期位置。",
     ["连续多个季度的收入、毛利率与存货序列", "行业产能、价格与需求数据", "当前估值与市场一致预期"]),
    ("fraud", r"造假|虚增|假账|做账|舞弊|水分|假的|是虚的|虚胖|财技",
     "从比率异常跳到财务造假",
     "利润与现金的差异有大量正常来源（备货、账期、税款时点）。认定舞弊需要审计证据、函证与调查，年报文本推不出。",
     ["审计意见与关键审计事项", "应收账款前五名与账龄、函证情况", "监管问询函及回复"]),
    ("demand", r"卖不出去|卖不动|滞销|没人买|需求不行|需求下滑|订单下滑",
     "从存货增加跳到产品滞销",
     "存货增加也可能来自原材料备货或在手订单交付前的在产品；只看总额分不出是哪一种。",
     ["存货构成：原材料 / 在产品 / 库存商品", "存货跌价准备计提比例的变化", "合同负债或在手订单披露"]),
    ("collection", r"收不回|回款差|回款难|坏账|赖账|被拖欠",
     "从应收增加跳到收不回钱",
     "应收随收入扩张而增加是常态；判断回款质量要看账龄结构和信用减值，而不是余额本身。",
     ["应收账款账龄分布", "信用减值损失与坏账准备比例", "前五名应收对象集中度"]),
    ("slowdown", r"放缓|变缓|变慢|减速|增速下滑|增速下降|增速回落|增长乏力|见顶",
     "从单年数据推断增速放缓",
     "“放缓”需要至少两个增速做比较，即至少三年的数据。资料库中有上一年年报时，火眼会自动计算。",
     ["上一年年报（用于计算上年增速）", "季度收入增速序列"]),
    ("absolute", r"必然|一定|肯定|注定|毫无疑问|绝对|百分百|100%",
     "绝对化表述",
     "两期财务数据最多支持“存在某种迹象”，不支持“必然”。",
     []),
)


def _yuan(fact, side="current"):
    try:
        return Decimal(fact[side]) * UNITS[fact["unit"]] if fact and fact.get(side) is not None else None
    except (InvalidOperation, KeyError, TypeError):
        return None


def _growth(fact):
    if (fact or {}).get("disclosed_not_applicable"):
        return None
    c, p = _yuan(fact), _yuan(fact, "previous")
    return (c / p - 1) * 100 if c is not None and p is not None and p > 0 else None


def _f(value, digits=2):
    return f"{value:.{digits}f}"


def _yi(value):
    return f"{value / Decimal(100000000):.2f} 亿元"


def _metrics_in(clause):
    found, taken = [], clause
    for mid, label, words, kind in METRICS:
        for word in words:
            at = taken.find(word)
            if at >= 0:
                found.append((at, mid, label, kind))
                # Blank out the matched word so "毛利率" does not also count as "利润"-like matches later.
                taken = taken[:at] + "□" * len(word) + taken[at + len(word):]
                break
    return [item[1:] for item in sorted(found)]


def _direction(clause):
    if re.search(NEG + r"[^，。]{0,4}" + UP, clause) or re.search(r"不增反降|增收不增利", clause):
        return "not_up"
    if re.search(NEG + r"[^，。]{0,4}" + DOWN, clause):
        return "not_down"
    if re.search(DOWN, clause):
        return "down"
    if re.search(FLAT, clause):
        return "flat"
    if re.search(UP, clause):
        return "up"
    return None


def _number(clause):
    if "翻倍" in clause or "翻番" in clause:
        return Decimal(100)
    m = re.search(r"(\d+(?:\.\d+)?)\s*[%％]", clause)
    return Decimal(m.group(1)) if m else None


class Checker:
    def __init__(self, report, prior=None):
        d = report.get("diagnosis") or {}
        self.report = report
        self.facts = {f["id"]: f for f in d.get("facts", [])}
        self.indicators = {i["id"]: i for i in d.get("indicators", [])}
        self.cards = {c["id"]: c for c in d.get("cards", [])}
        self.bridge = report.get("bridge") or {}
        self.prior = {f["id"]: f for f in ((prior or {}).get("diagnosis") or {}).get("facts", [])}

    def change(self, mid, kind):
        """Return (value, unit_label) for a metric's change: growth % for facts, pp change for ratios."""
        if kind == "indicator":
            row = self.indicators.get(mid) or {}
            return (Decimal(row["change_pp"]), "pp") if row.get("change_pp") is not None else (None, "pp")
        return _growth(self.facts.get(mid)), "%"

    def source(self, mid, kind):
        if kind == "indicator":
            row = self.indicators.get(mid) or {}
            ids = row.get("fact_ids") or []
            return [self._src(self.facts.get(i)) for i in ids[:2] if self._src(self.facts.get(i))]
        src = self._src(self.facts.get(mid))
        return [src] if src else []

    @staticmethod
    def _src(fact):
        if not fact or not fact.get("evidence_id"):
            return None
        return {"label": fact.get("label"), "page": fact.get("page"), "evidence_id": fact["evidence_id"]}

    def single(self, clause, mid, label, kind, direction):
        value, unit = self.change(mid, kind)
        if value is None:
            return "unverifiable", f"未提取到{label}的两期可比数据，无法核对。"
        strong = bool(re.search(STRONG, clause))
        big = Decimal(3) if unit == "pp" else Decimal(30)
        small = Decimal(1) if unit == "pp" else Decimal(10)
        actual = f"{label}{'变化' if unit == 'pp' else '同比'} {'+' if value >= 0 else ''}{_f(value)}{unit}"
        stated = _number(clause)
        if stated is not None and unit == "%" and direction in ("up", "down"):
            target = stated if direction == "up" else -stated
            sign = '+' if target >= 0 else ''
            if re.search(r"超过|超|逾|以上|高于|多于|不止", clause):
                ok, rule = (value > target if target >= 0 else value < target), f"规则：“超过 {stated}%”"
            elif re.search(r"不到|不足|低于|以下|少于|不超过", clause):
                ok, rule = (value < target if target >= 0 else value > target), f"规则：“不到 {stated}%”"
            else:
                tol = Decimal(5) if re.search(r"约|左右|近|大约|翻", clause) else Decimal(1)
                ok, rule = abs(value - target) <= tol, f"规则：与陈述相差不超过 {tol} 个百分点"
            return ("consistent" if ok else "contradicted"), f"{actual}；陈述 {sign}{_f(target)}%（{rule}）。"
        if direction == "up":
            if value <= 0:
                return "contradicted", f"{actual}，并未增长。"
            if strong and value < big:
                return "partial", f"{actual}：方向一致，但幅度不足以称为“大幅”（规则：≥{big}{unit}）。"
            return "consistent", f"{actual}。"
        if direction == "down":
            if value >= 0:
                return "contradicted", f"{actual}，并未下降。"
            if strong and value > -big:
                return "partial", f"{actual}：方向一致，但幅度不足以称为“大幅”（规则：≥{big}{unit}）。"
            return "consistent", f"{actual}。"
        if direction == "not_up":
            limit = small if strong else Decimal(0)
            return ("consistent" if value <= limit else "contradicted"), f"{actual}" + (
                f"；规则：“没有明显增长”按 ≤{limit}{unit} 判断。" if strong else "。")
        if direction == "not_down":
            return ("consistent" if value >= 0 else "contradicted"), f"{actual}。"
        if direction == "flat":
            return ("consistent" if abs(value) <= small else "contradicted"), f"{actual}；规则：“持平”按 ±{small}{unit} 判断。"
        return None, None

    def pair(self, a, b, relation, growth_mode):
        (ma, la, ka), (mb, lb, kb) = a, b
        if growth_mode:
            va, _ = self.change(ma, ka)
            vb, _ = self.change(mb, kb)
            what = "增速"
            fmt = lambda v: f"{_f(v)}%"
        else:
            if ma == "cashflow" and mb == "profit" and self.facts.get("total_profit", {}).get("current") is not None:
                mb, lb = "total_profit", "合并净利润"
            if mb == "cashflow" and ma == "profit" and self.facts.get("total_profit", {}).get("current") is not None:
                ma, la = "total_profit", "合并净利润"
            va, vb = _yuan(self.facts.get(ma)), _yuan(self.facts.get(mb))
            what = ""
            fmt = _yi
        if va is None or vb is None:
            return "unverifiable", f"未提取到{la}或{lb}的可比数据。"
        holds = va < vb if relation == "low" else va > vb
        text = f"{la}{what} {fmt(va)}，{lb}{what} {fmt(vb)}。"
        return ("consistent" if holds else "contradicted"), text

    def check(self, text):
        text = (text or "").strip()[:500]
        infer = INFER.search(text)
        fact_part, conclusion = (text[:infer.start()], text[infer.start():]) if infer else (text, "")
        atoms, previous = [], None
        for clause in [c.strip() for c in SPLIT.split(fact_part) if c and c.strip()]:
            metrics = _metrics_in(clause)
            relation = "low" if re.search(LOW, clause) else "high" if re.search(HIGH, clause) else None
            growth_mode = bool(re.search(r"增速|增幅|增长率|跟上|跟不上|赶不上|没跟上", clause))
            if relation and len(metrics) == 1 and previous and growth_mode:
                # "现金流没跟上" compares the new metric against the one mentioned in the previous clause.
                metrics = metrics + [previous]
            if not metrics:
                continue
            if relation and len(metrics) >= 2:
                a, b = metrics[0], metrics[1]
                verdict, detail = self.pair(a, b, relation, growth_mode)
                atoms.append(self._atom(clause, [a, b], verdict, detail))
            else:
                direction = _direction(clause)
                if re.search(r"没跟上|跟不上|赶不上", clause) and previous:
                    verdict, detail = self.pair(metrics[0], previous, "low", True)
                    atoms.append(self._atom(clause, [metrics[0], previous], verdict, detail))
                elif direction:
                    m = metrics[0]
                    verdict, detail = self.single(clause, *m, direction)
                    atoms.append(self._atom(clause, [m], verdict, detail))
                else:
                    atoms.append(self._atom(clause, metrics[:1], "unverifiable", "识别到指标但没有可核对的方向或数值。"))
            previous = metrics[0]
        leaps = self.leaps(conclusion or text, atoms, bool(conclusion))
        mentioned = {mid for a in atoms for mid in a["metrics"]}
        signals = []
        for mid in mentioned:
            card = self.cards.get(CARD_FOR.get(mid))
            if card and card["id"] not in [s["id"] for s in signals]:
                signals.append({"id": card["id"], "title": card["title"], "status": card["status"], "conclusion": card["conclusion"]})
        counts = {k: sum(a["verdict"] == k for a in atoms) for k in ("consistent", "partial", "contradicted", "unverifiable")}
        return {"version": VERSION, "text": text, "notice": NOTICE, "fact_part": fact_part, "conclusion": conclusion,
                "atoms": atoms, "leaps": leaps, "signals": signals, "explanations": self.explain(mentioned),
                "counts": counts, "headline": self.headline(atoms, counts, leaps)}

    def _atom(self, clause, metrics, verdict, detail):
        labels = {mid: label for mid, label, *_ in METRICS}
        sources = [s for m in metrics for s in self.source(m[0], m[2])]
        return {"clause": clause, "metrics": [m[0] for m in metrics], "labels": [labels[m[0]] for m in metrics],
                "verdict": verdict, "detail": detail, "sources": sources}

    def leaps(self, text, atoms, has_inference):
        out = []
        for lid, pattern, title, why, needs in LEAPS:
            m = re.search(pattern, text)
            if not m:
                continue
            counter, support = [], []
            if lid == "fraud":
                if self.bridge.get("status") == "balanced":
                    occupied = [r for r in self.bridge["rows"] if r["id"] in ("inventory", "receivables") and r["current"] and Decimal(r["current"]) < 0]
                    if occupied:
                        total = -sum(Decimal(r["current"]) for r in occupied)
                        counter.append({"text": f"现金流量表补充资料两期勾稽平衡，利润与现金的差额可以逐项追到存货、应收等变动（合计占用 {_yi(total)}），而不是“凭空消失”。",
                                        "page": self.bridge["page"], "evidence_id": self.bridge["evidence_id"]})
                audit = (self.report.get("profile") or {}).get("audit")
                if audit:
                    (counter if audit["value"] == "标准的无保留意见" else support).append(
                        {"text": f"审计意见：{audit['value']}。", "page": audit["page"], "evidence_id": audit["evidence_id"]})
            if lid == "demand":
                gi, gr = _growth(self.facts.get("inventory")), _growth(self.facts.get("revenue"))
                if gi is not None and gr is not None:
                    (support if gi > gr else counter).append({"text": f"存货同比 {_f(gi)}%，收入同比 {_f(gr)}%：存货{'跑赢' if gi > gr else '慢于'}收入。"})
            if lid == "collection":
                ga, gr = _growth(self.facts.get("receivables")), _growth(self.facts.get("revenue"))
                if ga is not None and gr is not None:
                    (support if ga > gr else counter).append({"text": f"应收同比 {_f(ga)}%，收入同比 {_f(gr)}%：应收{'跑赢' if ga > gr else '慢于'}收入。"})
            if lid == "slowdown":
                rows = []
                for mid, label in (("revenue", "营业收入"), ("profit", "归母净利润")):
                    g_now, g_old = _growth(self.facts.get(mid)), _growth(self.prior.get(mid))
                    if g_now is not None and g_old is not None:
                        rows.append((label, g_old, g_now))
                for label, g_old, g_now in rows:
                    (support if g_now < g_old else counter).append(
                        {"text": f"{label}增速：上年 {_f(g_old)}% → 本年 {_f(g_now)}%，{'放缓' if g_now < g_old else '加快'} {_f(abs(g_now - g_old))} 个百分点。"})
                if rows:
                    needs = ["季度收入增速序列（年度数据只能看到两个点）"]
            out.append({"id": lid, "trigger": m.group(), "title": title, "why": why, "needs": needs,
                        "support": support, "counter": counter, "inferred": has_inference})
        return out

    def explain(self, mentioned):
        """When profit is discussed, decompose the margin change instead of jumping to a story."""
        if not mentioned & {"profit", "revenue"}:
            return []
        rows = []
        net, gross, exp = (self.indicators.get(k) or {} for k in ("attributable_margin", "gross_margin", "expense_ratio"))
        if net.get("change_pp") is not None:
            rows.append({"label": "归母净利率变化", "value": net["change_pp"], "unit": "pp", "note": f"{net['previous']}% → {net['current']}%"})
        if gross.get("change_pp") is not None:
            rows.append({"label": "其中：毛利率变化", "value": gross["change_pp"], "unit": "pp", "note": f"{gross['previous']}% → {gross['current']}%，正值表示推高利润率"})
        if exp.get("change_pp") is not None:
            rows.append({"label": "其中：期间费用率变化", "value": str(-Decimal(exp["change_pp"])), "unit": "pp", "note": f"费用率 {exp['previous']}% → {exp['current']}%，上升记为负贡献"})
        if net.get("change_pp") is not None and gross.get("change_pp") is not None and exp.get("change_pp") is not None:
            rest = Decimal(net["change_pp"]) - Decimal(gross["change_pp"]) + Decimal(exp["change_pp"])
            rows.append({"label": "其余因素（税费、减值、投资收益、少数股东等）", "value": _f(rest), "unit": "pp", "note": "倒挤得出，口径混合，仅作方向参考"})
        dg, pg = _growth(self.facts.get("deducted_profit")), _growth(self.facts.get("profit"))
        if dg is not None and pg is not None:
            rows.append({"label": "扣非 vs 归母增速差", "value": _f(dg - pg), "unit": "pp", "note": "为负说明非经常性损益贡献了更多增长"})
        return rows

    @staticmethod
    def headline(atoms, counts, leaps):
        if not atoms and not leaps:
            return "没有识别到可核对的财务指标。试试包含“收入、利润、现金流、毛利率、存货、应收”等词的句子。"
        parts = []
        if atoms:
            parts.append(f"{len(atoms)} 条事实中，{counts['consistent']} 条与年报一致" +
                         (f"，{counts['partial']} 条部分成立" if counts["partial"] else "") +
                         (f"，{counts['contradicted']} 条与年报不符" if counts["contradicted"] else "") +
                         (f"，{counts['unverifiable']} 条无法核对" if counts["unverifiable"] else ""))
        if leaps:
            parts.append(f"结论有 {len(leaps)} 处推理跳跃需要额外证据")
        return "；".join(parts) + "。"


def check_claim(report, text, prior=None):
    return Checker(report, prior).check(text)
