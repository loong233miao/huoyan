"""Local, evidence-linked screening. Hypotheses and keyword leads are not causes."""

import re
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP, localcontext

from app.automatic import (AMOUNT, CELL, analyze_automatically, compact_with_positions,
                           empty_item, extract_item, fingerprint, shanghai_rows, beijing_rows)
from app.core import UNITS, number

VERSION = "business-diagnosis-v3"
NOTICE = "本地规则经营诊断，未经人工确认；信号不是因果结论、审计意见或投资建议，不判断周期位置或预测股价。"
LABELS = {
    "revenue": "营业收入", "profit": "归母净利润", "cashflow": "经营现金流净额",
    "deducted_profit": "扣非归母净利润", "statement_revenue": "合并利润表营业收入",
    "cost": "营业成本", "selling": "销售费用", "administrative": "管理费用",
    "research": "研发费用", "financial": "财务费用", "total_profit": "合并净利润", "profit_before_tax": "合并利润总额",
    "receivables": "应收账款账面价值", "inventory": "存货账面价值", "equity": "期末归母净资产",
    "fixed_assets": "固定资产", "construction": "在建工程", "assets": "资产总计", "intangibles": "无形资产",
}
ROWS = {
    "income": {"statement_revenue": "营业收入", "cost": "营业成本", "selling": "销售费用",
               "administrative": "管理费用", "research": "研发费用", "financial": "财务费用",
               "total_profit": "净利润", "profit_before_tax": "利润总额"},
    "balance": {"receivables": "应收账款", "inventory": "存货", "equity": "归属于母公司所有者权益合计",
                "fixed_assets": "固定资产", "construction": "在建工程", "assets": "资产总计", "intangibles": "无形资产"},
}
SECTION = re.compile(r"(合并|母公司)(资产负债表|利润表|现金流量表|所有者权益变动表)")
STOP = re.compile(r"财务报表附注|公司基本情况|审计报告")
D = Decimal


def fmt(value):
    with localcontext() as ctx:
        ctx.prec = max(64, value.adjusted() + 8)
        return str(value.quantize(D("0.01"), rounding=ROUND_HALF_UP))


def missing(key, reason="未识别到支持的明确表头、人民币单位和两期数据；未填零。"):
    return {**empty_item(key, LABELS[key], reason), "table": None}


def resolve(key, rows):
    valid = [row for row in rows if row["current"] is not None]
    signatures = {(r["current"], r["previous"], r["unit"], r["period"]) for r in valid}
    if len(signatures) > 1:
        return missing(key, "同指标存在冲突表格，未自动选值。")
    return valid[0] if valid else missing(key)


def key_deducted(report):
    label = "归属于上市公司股东的扣除非经常性损益的净利润"
    rows = [item | {"label": LABELS["deducted_profit"], "table": "主要会计数据表"}
            for table in shanghai_rows(report, (("deducted_profit", label),))
            for item in table["deducted_profit"]]
    rows.extend(item | {"label": LABELS["deducted_profit"], "table": "主要会计数据表"}
                for table in beijing_rows(report, (("deducted_profit", "归属于上市公司股东的扣除非经常性损益后的净利润"),))
                for item in table.get("deducted_profit", []))
    for e in report.get("evidence", []):
        text, positions = compact_with_positions(e["text"])
        heading = text.find("主要会计数据和财务指标")
        if heading < 0:
            continue
        header = re.search(r"(20\d{2})年(20\d{2})年本年比上年增减(20\d{2})年", text[heading:])
        if not header:
            continue
        year, previous, third = map(int, header.groups())
        if (previous, third) != (year - 1, year - 2):
            continue
        end = heading + header.end()
        row_start = text.find("营业收入", end)
        between = text[end:row_start] if row_start >= 0 else "unsupported"
        if between not in ("", "调整前调整后调整后调整前调整后") or any(
                token in text[heading:end] for token in ("美元", "外币")):
            continue
        item = extract_item(text, positions, e, year, end, bool(between), "deducted_profit", label)
        item.update(label=LABELS["deducted_profit"], table="主要会计数据表")
        rows.append(item)
    return resolve("deducted_profit", rows)


def statement_facts(report):
    candidates = {key: [] for group in ROWS.values() for key in group}
    context = None
    for e in report.get("evidence", []):
        text, positions = compact_with_positions(e["text"])
        marks = sorted([(m.start(), m.end(), m) for m in SECTION.finditer(text)] +
                       [(m.start(), m.end(), None) for m in STOP.finditer(text)])
        spans = []
        start = 0
        for left, right, match in marks:
            spans.append((start, left, context))
            context = None
            if match and match[1] == "合并" and match[2] in ("资产负债表", "利润表"):
                context = {"kind": "balance" if match[2] == "资产负债表" else "income",
                           "table": match.group(), "unit": None, "year": None, "age": 0,
                           "columns": False, "notes": False, "foreign": False}
            start = right
        spans.append((start, len(text), context))
        # Context objects are shared only across actual continuation pages.
        for left, right, ctx in spans:
            if not ctx or ctx["age"] > 5 or left == right:
                continue
            part = text[left:right]
            if re.search(r"币种[:：](?!人民币|CNY|RMB)", part) or any(
                    currency in part[:500] for currency in ("美元", "港元", "欧元", "外币")):
                ctx["foreign"] = True
            unit = re.search(r"单位[:：](人民币)?(亿元|万元|元)(?:币种[:：](?:人民币|CNY|RMB))?(?=项目|编制|20|$)", part)
            explicit_unit = re.search(r"单位[:：]([^\d项目编制\s]{1,12})", part)
            if explicit_unit and not unit:
                ctx["unit"] = None
            elif unit:
                ctx["unit"] = unit[2]
            if ctx["kind"] == "income":
                years = re.search(r"项目(附注)?(20\d{2})年度?(20\d{2})年度?", part)
                if years:
                    ctx["notes"] = bool(years[1])
                    ctx["year"] = int(years[2]) if int(years[3]) == int(years[2]) - 1 else None
                # A statement with adjustment columns needs a separate parser.
                if any(t in part[:500] for t in ("调整前", "调整后", "重述")):
                    ctx["year"] = None
            else:
                date = re.search(r"(20\d{2})年12月31日", part)
                if date:
                    ctx["year"] = int(date[1])
                cols = re.search(r"项目(附注)?(?:期末余额期初余额|(20\d{2})年12月31日(20\d{2})年12月31日)", part[:500])
                if cols:
                    ctx["notes"] = bool(cols[1])
                    ctx["columns"] = not cols[2] or (int(cols[2]) == ctx["year"] and int(cols[3]) == ctx["year"] - 1)
                if any(t in part[:500] for t in ("调整前", "调整后", "重述")):
                    ctx["year"] = None
            if (not ctx["unit"] or not ctx["year"] or ctx["foreign"] or
                    (ctx["kind"] == "balance" and not ctx["columns"])):
                continue
            for key, label in ROWS[ctx["kind"]].items():
                # Exact row names followed by optional loss annotation, then exactly two cells.
                pattern = re.escape(label) + r"(?:[（(][^）)]*[）)])?"
                for match in re.finditer(pattern, part):
                    if key == "total_profit" and match.start() and re.match(r"[\u4e00-\u9fff]", part[match.start() - 1]):
                        continue
                    original_start = positions[left + match.start()]
                    line_prefix = e["text"][e["text"].rfind("\n", 0, original_start) + 1:original_start].strip()
                    if line_prefix and not re.fullmatch(r"[一二三四五六七八九十\d]+[、.．]|其中[:：]|减[:：]|加[:：]", line_prefix):
                        continue
                    offset = left + match.end()
                    if ctx["notes"]:
                        # Parse the raw row, so the footnote index cannot merge into an amount.
                        start_raw = positions[offset - 1] + 1
                        row = re.match(rf"[ \t：:]+(?:[一二三四五六七八九十]+[、.．]\s*\d+(?:[.．]\d+)?[ \t]+)?"
                                       rf"({AMOUNT})[ \t]+({AMOUNT})[ \t\r]*(?=\n|$)", e["text"][start_raw:positions[right - 1]+1])
                        if not row:
                            continue
                        raw_values = [re.sub(r"\s+", "", v).replace("−", "-") for v in row.groups()]
                        quote = e["text"][original_start:start_raw+row.end()].rstrip()
                    else:
                        boundary = re.search(r"[\u4e00-\u9fff]", text[offset:right])
                        end = offset + boundary.start() if boundary else right
                        body = re.sub(r"(?<=\.\d{2})\d+、$", "", text[offset:end]).strip("：:（(")
                        tokens = list(CELL.finditer(body))
                        if len(tokens) != 2 or CELL.sub("", body) or any("%" in t.group() or "％" in t.group() for t in tokens):
                            continue
                        raw_values = [t.group() for t in tokens]
                        quote = e["text"][original_start:positions[end - 1] + 1]
                    try:
                        values = [number(v) for v in raw_values]
                    except InvalidOperation:
                        continue
                    row = missing(key)
                    row.update(current=str(values[0]), previous=str(values[1]), unit=ctx["unit"],
                               period=f'{ctx["year"]}年度', previous_period=f'{ctx["year"] - 1}年度',
                               baseline="期初余额" if ctx["kind"] == "balance" else "上年同期",
                               scope="合并", table=ctx["table"], evidence_id=e["id"], page=e["page"],
                               quote=quote,
                               reason="本地规则提取，未经人工确认。", status="extracted")
                    candidates[key].append(row)
        if context:
            context["age"] += 1
    return {key: resolve(key, rows) for key, rows in candidates.items()}


def retrieve_leads(report):
    terms = ("毛利率", "研发费用", "应收账款", "存货", "现金流", "非经常性损益")
    leads = []
    for e in report.get("evidence", []):
        for term in terms:
            if sum(term in lead["terms"] for lead in leads) >= 2:
                continue
            for match in re.finditer(term, e["text"]):
                quote = e["text"][max(0, match.start() - 70):match.end() + 170]
                if not re.search(r"原因|主要系|由于|导致|增加|减少|下降|上升|增长", quote):
                    continue
                leads.append({"id": f"lead-{len(leads) + 1}", "terms": [term], "quote": quote,
                              "evidence_id": e["id"], "page": e["page"], "kind": "keyword_lead",
                              "causality_verified": False})
                break
    return leads


def diagnose(report):
    auto = report.get("automatic") or analyze_automatically(report)
    facts = {i["id"]: dict(i, table="主要会计数据表") for i in auto["items"]}
    facts["deducted_profit"] = key_deducted(report)
    facts.update(statement_facts(report))
    limitations = ["目前仅分析本期与比较期两期，不能据此识别持续趋势、季度拐点或行业周期。",
                   "关键词命中的原文只是调查线索，未自动核实其期间、业务范围、因果或管理层陈述真实性。",
                   "期末应收与存货占全年收入比只反映相对规模，不等于周转效率；余额为账面价值。",
                   "提取范围有限，缺项不代表企业未披露；没有行业基准或经过标定的企业风险评分。"]

    def value(key, side="current"):
        f = facts[key]
        return D(f[side]) * UNITS[f["unit"]] if f.get(side) is not None and f.get("unit") in UNITS else None

    def available(*keys):
        periods = {(facts[k].get("period"), facts[k].get("previous_period")) for k in keys}
        return len(periods) == 1 and all(value(k, side) is not None for k in keys for side in ("current", "previous"))

    def growth(key):
        if facts[key].get("disclosed_not_applicable"):
            return None
        c, p = value(key), value(key, "previous")
        return (c / p - 1) * 100 if c is not None and p is not None and p > 0 else None

    # Cross-table ratios require a two-period revenue anchor to prevent silent scope mixing.
    anchored = available("revenue", "statement_revenue") and all(
        value("revenue", side) == value("statement_revenue", side) for side in ("current", "previous"))
    if not anchored:
        limitations.append("主要指标表与合并利润表收入未完成两期口径核对：跨表成本、费用和合并净利润比率暂不计算。")
    indicators = []

    def ratio(mid, label, numerator, denominator, formula, anchor=False):
        ready = available(numerator, denominator) and (anchored or not anchor)
        vals = []
        for side in ("current", "previous"):
            a, b = value(numerator, side), value(denominator, side)
            vals.append(a / b * 100 if ready and b is not None and b > 0 else None)
        row = {"id": mid, "label": label, "current": fmt(vals[0]) if vals[0] is not None else None,
               "previous": fmt(vals[1]) if vals[1] is not None else None,
               "change_pp": fmt(vals[0] - vals[1]) if all(v is not None for v in vals) else None,
               "unit": "%", "formula": formula, "fact_ids": [numerator, denominator]}
        indicators.append(row)
        return vals

    net = ratio("attributable_margin", "归母净利润 / 营业收入", "profit", "revenue", "归母净利润 ÷ 营业收入 × 100%（非合并净利率）")
    cash = ratio("cash_conversion", "经营现金流 / 合并净利润", "cashflow", "total_profit", "经营现金流净额 ÷ 合并净利润 × 100%", True)
    ar = ratio("receivables_share", "期末应收账款 / 全年收入", "receivables", "revenue", "期末应收账款账面价值 ÷ 全年营业收入 × 100%")
    inv = ratio("inventory_share", "期末存货 / 全年收入", "inventory", "revenue", "期末存货账面价值 ÷ 全年营业收入 × 100%")
    cost_ratio = ratio("gross_margin", "毛利率", "cost", "revenue", "(营业收入 − 营业成本) ÷ 营业收入 × 100%", True)
    gross = [100 - v if v is not None else None for v in cost_ratio]
    indicators[-1].update(current=fmt(gross[0]) if gross[0] is not None else None,
                          previous=fmt(gross[1]) if gross[1] is not None else None,
                          change_pp=fmt(gross[0] - gross[1]) if all(v is not None for v in gross) else None)
    expense_keys = ("selling", "administrative", "research", "financial")
    expense = []
    for side in ("current", "previous"):
        ready = anchored and available("revenue", *expense_keys) and value("revenue", side) > 0
        expense.append(sum(value(k, side) for k in expense_keys) / value("revenue", side) * 100 if ready else None)
    indicators.append({"id": "expense_ratio", "label": "期间费用率（四项合计）", "unit": "%",
                       "current": fmt(expense[0]) if expense[0] is not None else None,
                       "previous": fmt(expense[1]) if expense[1] is not None else None,
                       "change_pp": fmt(expense[0] - expense[1]) if all(v is not None for v in expense) else None,
                       "formula": "(销售 + 管理 + 研发 + 财务费用) ÷ 营业收入 × 100%", "fact_ids": ["revenue", *expense_keys]})
    cards = []

    def card(cid, title, keys, ready, triggered, conclusion, normal, alternatives, checks, formulas):
        status = "attention" if ready and triggered else "observed" if ready else "insufficient"
        cards.append({"id": cid, "title": title, "status": status,
                      "conclusion": conclusion if status == "attention" else normal if ready else "缺少可比数据、正数基期或跨表口径锚点，本项暂不判断。",
                      "fact_ids": keys, "formulas": formulas if ready else [],
                      "alternatives": alternatives, "checks": checks,
                      "missing": [LABELS[k] for k in keys if not available(k)],
                      "lead_terms": {"growth": ["毛利率", "研发费用"], "cash": ["现金流", "应收账款"],
                                     "receivables": ["应收账款"], "inventory": ["存货"],
                                     "margin": ["毛利率", "研发费用"], "nonrecurring": ["非经常性损益"]}[cid]})

    rg, pg = growth("revenue"), growth("profit")
    ready = available("revenue", "profit") and rg is not None and pg is not None and all(v is not None for v in net)
    card("growth", "增长质量 · 增收是否增利", ["revenue", "profit"], ready,
         ready and rg > 0 and rg - pg >= 10 and net[0] < net[1],
         "收入增速显著快于归母利润，利润转化比例下降；提示盈利承压线索，不等于增长见顶。",
         "当前两期数据未触发“收入增速高于利润至少10个百分点且利润转化比例下降”的规则，不代表无经营风险。",
         ["毛利承压或低毛利业务占比增加。", "研发、销售投入前置，或上年存在一次性收益。"],
         ["对照毛利率、四项费用及扣非利润；核实合并范围和少数股东损益。", "补充连续季度与产品价格数据，区分短期投入和持续压力。"],
         [f"收入同比 {fmt(rg)}%；归母利润同比 {fmt(pg)}%；增速差 {fmt(rg - pg)} 个百分点。" if ready else "",
          f"归母净利润/收入：{fmt(net[1])}% → {fmt(net[0])}%。" if ready else ""])
    ready = available("cashflow", "total_profit") and anchored and all(v is not None for v in cash)
    card("cash", "利润含金量 · 现金是否跟上", ["cashflow", "total_profit", "revenue", "statement_revenue"], ready,
         ready and (cash[0] < 80 or cash[0] - cash[1] <= -20),
         "经营现金对合并净利润的覆盖偏低或明显回落，需追查营运资金占用和收付款时点。",
         "未触发现金覆盖低于80%或下降至少20个百分点的初筛条件；现金与利润口径仍需复核。",
         ["应收或存货增加占用现金。", "付款时点、税款或季节性结算变化，也可能造成差异。"],
         ["查现金流量表补充资料中净利润调节至经营现金流的项目。", "查应收账龄、合同资产、预付款和应付变动；不能据此认定收入虚增。"],
         [f"经营现金流/合并净利润：{fmt(cash[1])}% → {fmt(cash[0])}%。" if ready else ""])
    for cid, title, vals in (("receivables", "回款观察 · 应收是否跑赢收入", ar), ("inventory", "库存观察 · 备货是否超出增长", inv)):
        g = growth(cid)
        ready = available(cid, "revenue") and rg is not None and g is not None and all(v is not None for v in vals)
        noun = "应收账款" if cid == "receivables" else "存货"
        card(cid, title, [cid, "revenue"], ready, ready and g - rg >= 10 and vals[0] > vals[1],
             f"{noun}增速高于收入至少10个百分点，相对收入规模上升；提示资金占用，尚不能认定回款恶化或滞销。",
             f"未触发{noun}增速明显高于收入的规则；不能据此排除账龄、减值或结构性问题。",
             ["扩张备货、客户信用期或业务季节性变化。", "也可能存在回款变慢或需求不及预期，需要独立证据。"],
             [f"查{noun}构成、账龄或库龄、减值准备及管理层解释。", "补充季度平均余额、销售成本及可比业务范围，进一步研究周转变化。"],
             [f"{noun}同比 {fmt(g)}%；收入同比 {fmt(rg)}%。" if ready else "",
              f"期末{noun}/全年收入：{fmt(vals[1])}% → {fmt(vals[0])}%。" if ready else ""])
    ready = all(v is not None for v in gross + expense)
    card("margin", "盈利结构 · 毛利与费用的夹击", ["revenue", "statement_revenue", "cost", *expense_keys], ready,
         ready and gross[0] < gross[1] and expense[0] > expense[1],
         "毛利率下降且期间费用率上升，两项变化同时压缩利润空间；不据此断言产品降价或行业衰退。",
         "未同时出现毛利率下降与期间费用率上升；仍应分别查看变化原因。",
         ["原材料、价格或产品组合变化可能影响毛利。", "新产品研发和市场开拓可能暂时提高费用率。"],
         ["查分产品毛利、成本构成、研发及销售投入说明。", "费用率和毛利率只是利润桥的一部分，不能将其直接归因为最终利润变化。"],
         [f"毛利率：{fmt(gross[1])}% → {fmt(gross[0])}%；四项期间费用率：{fmt(expense[1])}% → {fmt(expense[0])}%。" if ready else ""])
    dg = growth("deducted_profit")
    ready = available("profit", "deducted_profit") and pg is not None and dg is not None
    card("nonrecurring", "主营观察 · 扣非与归母是否分化", ["profit", "deducted_profit"], ready,
         ready and ((pg > 0 and dg < 0) or pg - dg >= 10),
         "归母与扣非利润增速出现明显分化，需关注非经常性损益影响；尚未确定具体来源。",
         "未触发归母增速高于扣非至少10个百分点或两者一增一降的条件；扣非利润也不等同于全部主营利润。",
         ["政府补助、资产处置等项目可能拉开差距。", "上年基数与非经常性损益分类变化也可能影响比较。"],
         ["查非经常性损益明细及税后归属金额。", "用同口径多年扣非表现验证持续性，不能只看一年。"],
         [f"归母净利润同比 {fmt(pg)}%；扣非归母净利润同比 {fmt(dg)}%。" if ready else ""])
    attention = sum(c["status"] == "attention" for c in cards)
    decided = sum(c["status"] != "insufficient" for c in cards)
    return {"version": VERSION, "notice": NOTICE, "facts": list(facts.values()), "indicators": indicators,
            "cards": cards, "leads": retrieve_leads(report), "attention_count": attention, "decided_count": decided,
            "extracted_count": sum(value(k) is not None for k in facts), "fact_count": len(facts),
            "summary": f"6个诊断主题中，{decided}项具备初筛条件，{attention}项触发关注信号。关注数不是企业风险评级。",
            "limitations": limitations, "source_fingerprint": fingerprint(report),
            "model_connected": False, "agentarts_connected": False, "human_confirmed": False,
            "whole_document_checked": False,
            "method": "Decimal确定性计算 + 显式阈值筛选 + 原文关键词线索；无模型语义或因果验证。"}
