"""问火眼: understand a loosely worded question, confirm the reading, answer only from computed facts.

Rules map wording to intents by default. If a model is configured it may classify the intent and
rephrase the answer, but every number still comes from the program and passes the firewall.
"""
import re
from decimal import Decimal

from app.claims import check_claim
from app.llm import NUMBER, firewall
from app.narrative import NAMES, _f, _growth, _norm, _pct, _yuan, brief, cash_ratio, explanations, line

VERSION = "ask-v1"
INTENTS = {
    "market": ("股价、买卖或估值", r"能买|可以买|买入|卖出|会不会跌|会不会涨|股价|涨吗|跌吗|目标价|抄底|估值|投资|值不值得买|该不该"),
    "cash": ("利润有没有变成真金白银的经营现金", r"到账|现金|含金量|真金白银|钱呢|钱去哪|钱在哪|利润.{0,3}虚|纸面"),
    "receivables": ("应收账款和回款情况", r"应收|欠|账期|赊|收不回|回款"),
    "inventory": ("存货是否积压", r"存货|库存|卖不出|卖不动|积压|仓库|滞销|压货"),
    "nonrecurring": ("利润是否依赖一次性收益", r"补贴|非经常|一次性|扣非|投资收益|卖资产"),
    "growth": ("收入增长有没有转化成利润", r"增收不增利|利润(?:没|不)?(?:跟上|涨|增长)|赚钱能力|盈利能力|成长"),
    "margin": ("毛利率与费用率的变化", r"毛利|费用率|费用|利润率|成本"),
    "trend": ("和上一年相比的变化", r"去年|上年|上一年|变差|变好|放缓|加快|趋势|比以前"),
    "explain": ("年报里管理层自己的解释是否站得住", r"为什么|怎么解释|原因|管理层|咋回事|怎么回事"),
    "overview": ("这份年报的整体情况", r"整体|怎么样|有没有坑|靠谱|总结|概括|体检|风险|大概"),
}
RELATED = {"cash": ["receivables", "inventory"], "receivables": ["cash", "explain"], "inventory": ["cash", "explain"],
           "nonrecurring": ["growth"], "growth": ["margin", "nonrecurring"], "margin": ["growth"], "trend": ["growth", "overview"],
           "explain": ["receivables", "inventory"], "overview": ["cash", "trend"], "market": ["overview", "cash"]}
INFER = re.compile(r"说明|意味着|所以|因此|预示|表明|证明|可见|看出|代表|导致|迹象|恐怕|必将|即将")
METRIC = re.compile(r"收入|营收|利润|现金|存货|库存|应收|毛利|费用")
QUESTION = re.compile(r"[？?]|为什么|为何|怎么|是否|能否|多少|正常吗|吗\s*$|么\s*$")


def is_question(text):
    return bool(QUESTION.search(text or '')) and not INFER.search(text or '')


def understand(text):
    text = (text or "").strip()
    hits = []
    for key, (_, pattern) in INTENTS.items():
        m = re.search(pattern, text)
        if m:
            hits.append((m.start(), key))
    intents = [k for _, k in sorted(hits)]
    if "market" in intents:
        intents = ["market"] + [i for i in intents if i != "market"]
    route = "claim" if INFER.search(text) and METRIC.search(text) else "answer" if intents else "search"
    return {"intents": intents, "route": route}


def _status_line(cards, card_id):
    card = cards.get(card_id)
    if not card:
        return None
    word = {"attention": "触发关注", "observed": "未触发规则", "insufficient": "数据不足、暂不判断"}.get(card.get("status"), "")
    return line(f"诊断规则“{card['title'].split(' · ')[0]}”：{word}。{card.get('conclusion', '')}", "规则")


def _vs_revenue(facts, item):
    g, rg = _growth(facts.get(item)), _growth(facts.get("revenue"))
    f = facts.get(item) or {}
    if g is None or rg is None:
        return line(f"未提取到{NAMES[item]}或营业收入的两期数据，无法比较。", "缺失")
    return line(f"{NAMES[item]}从 {_money(_yuan(f, 'previous'))} 到 {_money(_yuan(f))}，同比 {_pct(g)}；营业收入同比 {_pct(rg)}，"
                f"{'快于' if g > rg else '慢于'}收入 {_f(abs(g - rg))} 个百分点。", "计算", f.get("page"), f.get("evidence_id"))


def _money(value):
    from app.narrative import money
    return money(value)


def _explain_lines(expl, ids=None):
    out = []
    for e in expl:
        if ids and e["id"] not in ids:
            continue
        out.append(line(f"年报原文：{e['label']}变化“主要系{e['reason']}”。", "原文", e["page"], e["evidence_id"]))
        out.append(line(e["detail"], "计算", e["page"], e["evidence_id"]))
    return out


def _block(intent, report, expl, prior):
    d = report.get("diagnosis") or {}
    facts = {f["id"]: f for f in d.get("facts", [])}
    cards = {c["id"]: c for c in d.get("cards", [])}
    indicators = {i["id"]: i for i in d.get("indicators", [])}
    b = report.get("bridge") or {}
    lines = []
    if intent == "market":
        lines.append(line("火眼不预测股价，也不给买卖建议：年报只有两期会计数据，没有估值、市场预期和季度变化。下面是能用年报核实的部分。", "规则"))
    elif intent == "cash":
        ratio, prev = cash_ratio(report), cash_ratio(report, "previous")
        if ratio is None:
            lines.append(line("现金流量表补充资料未通过勾稽或未提取，暂不计算利润转现金比例。", "缺失"))
        else:
            lines.append(line(f"每 1 元净利润带来 {_f(ratio)} 元经营现金" + (f"，上期 {_f(prev)} 元" if prev is not None else "") + "。",
                              "计算", b.get("page"), b.get("evidence_id")))
            for x in (b.get("insights") or [])[1:3]:
                lines.append(line(f"{x['title']}。", "计算", b.get("page"), b.get("evidence_id")))
        lines.append(_status_line(cards, "cash"))
    elif intent in ("receivables", "inventory"):
        lines.append(_vs_revenue(facts, intent))
        lines += _explain_lines(expl, {intent})
        lines.append(_status_line(cards, intent))
    elif intent == "nonrecurring":
        pg, dg = _growth(facts.get("profit")), _growth(facts.get("deducted_profit"))
        if pg is None or dg is None:
            lines.append(line("未提取到扣非归母净利润或归母净利润的两期数据，无法比较。", "缺失"))
        else:
            lines.append(line(f"归母净利润同比 {_pct(pg)}，扣非归母净利润同比 {_pct(dg)}，差 {_f(pg - dg)} 个百分点。",
                              "计算", facts["profit"].get("page"), facts["profit"].get("evidence_id")))
        lines.append(_status_line(cards, "nonrecurring"))
    elif intent in ("growth", "margin"):
        rg, pg = _growth(facts.get("revenue")), _growth(facts.get("profit"))
        if intent == "growth":
            lines.append(line(f"营业收入同比 {_pct(rg)}，归母净利润同比 {_pct(pg)}。", "计算", facts["revenue"].get("page"), facts["revenue"].get("evidence_id"))
                         if rg is not None and pg is not None else line("未提取到收入或利润的两期数据。", "缺失"))
        for key, label in (("gross_margin", "毛利率"), ("expense_ratio", "四项期间费用率"), ("attributable_margin", "归母净利率")):
            i = indicators.get(key) or {}
            if i.get("current") is not None and i.get("previous") is not None:
                lines.append(line(f"{label} {i['previous']}% → {i['current']}%（{Decimal(i['change_pp']):+.2f} 个百分点）。", "计算"))
        lines += _explain_lines(expl, {"gross_margin"})
        lines.append(_status_line(cards, "growth" if intent == "growth" else "margin"))
    elif intent == "trend":
        old = {f["id"]: f for f in ((prior or {}).get("diagnosis") or {}).get("facts", [])}
        if not old:
            lines.append(line("资料库里没有同一公司上一年的年报，无法比较增速变化；上传后会自动配对。", "缺失"))
        for key in ("revenue", "profit", "cashflow"):
            g_now, g_old = _growth(facts.get(key)), _growth(old.get(key))
            if g_now is not None and g_old is not None:
                lines.append(line(f"{NAMES[key]}增速：上年 {_pct(g_old)} → 本年 {_pct(g_now)}，{'加快' if g_now > g_old else '放缓'} {_f(abs(g_now - g_old))} 个百分点。", "计算"))
    elif intent == "explain":
        lines += _explain_lines(expl) or [line("没有在年报中找到“主要系……”形式的变动解释。", "缺失")]
    elif intent == "overview":
        lines += brief(report, expl)["sentences"]
    lines = [l for l in lines if l]
    verdict = _verdict(report, intent)
    if verdict:
        lines.append(verdict)
    return {"intent": intent, "title": INTENTS[intent][0], "lines": lines}


VERDICT_TOPIC = {"cash": "cash", "receivables": "receivables", "inventory": "inventory", "nonrecurring": "nonrecurring",
                 "growth": "growth", "margin": "margin"}


def _verdict(report, intent):
    """Close every answer with the system's own judgment instead of leaving the reader with an open question."""
    from app.analyst import analysis_for
    a = analysis_for(report) if report.get("diagnosis") else None
    if not a:
        return None
    if intent in ("overview", "market", "trend"):
        return line(f"火眼研判：{a['headline']}", "研判")
    topic = next((t for t in a["topics"] if t["id"] == VERDICT_TOPIC.get(intent)), None)
    if not topic or topic["tone"] == "insufficient":
        return None
    text = topic["verdict"] + (topic["analysis"][0] if topic["analysis"] else "")
    reading = next((d for d in (a.get('semantic') or {}).get('disclosures', []) if d['topic'] == topic['id']), None)
    if reading:
        return line(f"火眼研判：{text}原文研读：{reading['reading']}", "研判", reading['page'], reading['evidence_id'])
    return line(f"火眼研判：{text}", "研判")


def _search(report, text, limit=5):
    words = [w for w in re.split(r"[\s，,。？?！!、]+", text) if len(w) >= 2]
    hits = []
    for e in report.get("evidence") or []:
        body = _norm(e.get("text") or "")
        for w in words:
            at = body.find(w)
            if at >= 0:
                hits.append({"page": e.get("page"), "evidence_id": e.get("id"), "term": w,
                             "snippet": body[max(0, at - 50): at + len(w) + 70]})
                break
        if len(hits) >= limit:
            break
    return hits


def model_unavailable(text):
    return {"version": VERSION, "question": text, "mode": "unavailable", "model_failed": True,
            "mode_note": "调用模型功能暂时失效，请稍后重试。本次未生成回答。", "route": "answer",
            "intents": [], "understood": "", "blocks": [], "alternatives": [], "hits": [],
            "claim": None, "summary": None, "firewall_dropped": 0,
            "notice": "未用规则猜测替代模型回答；报告中已有的本地复算结果不受影响。"}


def ask(report, text, prior=None, llm=None, intent=None):
    text = (text or "").strip()[:300]
    u = understand(text)
    if intent in INTENTS:
        # The user picked a reading from "不是这个意思？", so no guessing is needed.
        u = {"intents": [intent], "route": "answer"}
    mode, note = "rules", "规则模式：按关键词理解问题，答案只用程序已计算的数字。"
    intents = u["intents"]
    if llm is not None and llm.enabled and u["route"] != "claim" and intent not in INTENTS and "market" not in intents:
        try:
            picked = llm.classify(text, {k: v[0] for k, v in INTENTS.items()})
            if picked:
                intents, mode, note = picked, "model", "模型理解问题；数字仍由程序计算，并经过数字防火墙。"
            else:
                return model_unavailable(text)
        except Exception:
            return model_unavailable(text)
    route = u["route"] if u["route"] == "claim" or not intents else "answer"
    out = {"version": VERSION, "question": text, "mode": mode, "mode_note": note, "route": route, "intents": intents,
           "understood": "", "blocks": [], "alternatives": [], "hits": [], "claim": None, "summary": None, "firewall_dropped": 0,
           "notice": "回答只使用年报中已提取并复算的数据；每行标注来源类型。不预测股价，不构成投资建议。"}
    if route == "claim":
        out["understood"] = "这是一句带推论的判断，我先把它拆成事实与推论分别核对。"
        out["claim"] = check_claim(report, text, prior)
        return out
    if route == "search":
        out["hits"] = _search(report, text)
        out["understood"] = (f"没有对应的诊断主题，我在原文里找到 {len(out['hits'])} 处相关内容。" if out["hits"]
                             else "没有理解这个问题，也没有在原文中找到相关内容。可以试试：钱有没有到账、存货是不是太多、管理层怎么解释。")
        out["alternatives"] = [{"intent": k, "label": INTENTS[k][0]} for k in ("overview", "cash", "explain")]
        return out
    expl = explanations(report)
    expl_needed = any(i in ("receivables", "inventory", "explain", "growth", "margin", "overview") for i in intents)
    out["blocks"] = [_block(i, report, expl if expl_needed else [], prior) for i in intents[:3]]
    if intents[0] == "market":
        out["blocks"].append(_block("overview", report, expl, prior))
    labels = [INTENTS[i][0] for i in intents[:2]]
    out["understood"] = "我理解你在问：" + "，以及".join(labels) + "。"
    if intents[0] == "market":
        out["understood"] = "你在问股价或买卖。火眼不预测涨跌，我改为回答：年报能核实的整体情况。"
    shown = set(intents)
    out["alternatives"] = [{"intent": k, "label": INTENTS[k][0]} for k in RELATED.get(intents[0], []) if k not in shown][:3]
    if llm is not None and llm.enabled and mode == "model":
        lines = [l for b in out["blocks"] for l in b["lines"]]
        allowed = [n for l in lines for n in NUMBER.findall(l["text"].replace(",", ""))]
        try:
            out["summary"], out["firewall_dropped"] = firewall(llm.summarise(text, lines), allowed)
            if not out["summary"]:
                return model_unavailable(text)
        except Exception:
            return model_unavailable(text)
    return out
