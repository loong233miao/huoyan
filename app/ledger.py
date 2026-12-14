"""Derived provenance records; matching text does not certify financial semantics."""

import re
from decimal import InvalidOperation

from app.core import UNITS, number

VERSION = "ledger-v1"
NOTICE = "摘录匹配仅说明文字存在；数字所属指标、列、单位、期间和范围仍需人工核实。不代表整份年报已检查。"
TOKENS = re.compile(r"(?<![\d.,])[-+]?\d[\d,]*(?:\.\d+)?(?:[eE][-+]?\d+)?(?![\d.,])")


def compact(text):
    return re.sub(r"\s+", "", text or "")


def supports_value(quote, raw, kind):
    if kind == "direction":
        return raw in ("增长", "下降", "持平") and raw in quote
    try:
        expected = number(raw)
        for token in TOKENS.finditer(quote):
            if kind == "growth" and not re.match(r"\s*[%％]", quote[token.end():]):
                continue
            if number(token.group()) == expected:
                return True
    except (InvalidOperation, ValueError, TypeError):
        pass
    return False


def build_ledger(report):
    evidence = {item["id"]: item for item in report.get("evidence", [])}
    facts = []

    def add(owner, role, raw, unit, period, eid, quote, confirmed, kind):
        source = evidence.get(eid)
        matched = bool(source and compact(quote) and compact(quote) in compact(source["text"]))
        value_present = bool(matched and supports_value(quote, raw, kind))
        normalized = None
        try:
            if kind == "amount" and unit in UNITS:
                normalized = format(number(raw) * UNITS[unit], "f")
        except (InvalidOperation, ValueError, TypeError):
            pass
        issues = []
        if not source:
            issues.append("来源不存在")
        if not compact(quote):
            issues.append("尚未绑定原文摘录")
        elif not matched:
            issues.append("摘录与所选原文不匹配（仅忽略空白）")
        elif not value_present:
            issues.append("摘录未包含输入数值或方向；百分比需带百分号")
        if not confirmed:
            issues.append("尚未人工确认语义与口径")
        if not period or not owner.get("scope"):
            issues.append("期间或范围未填写")
        if kind == "amount" and normalized is None:
            issues.append("人民币金额无法标准化")
        prefix = "claim" if role == "statement" else "metric"
        facts.append({
            "id": f'{prefix}:{owner["id"]}:{role}', "owner_id": owner["id"], "role": role,
            "label": owner.get("label", owner.get("text", "")), "origin": "source",
            "raw_value": raw, "unit": unit, "normalized_cny": normalized,
            "currency": "CNY" if kind == "amount" and unit in UNITS else None,
            "period": period, "scope": owner.get("scope", ""), "evidence_id": eid,
            "quote": quote, "quote_matched": matched, "value_present": value_present,
            "human_confirmed": bool(confirmed), "ready": not issues, "issues": issues,
            "source_location": {"kind": report.get("source_type", "synthetic" if report.get("synthetic") else "pdf"),
                                "index": source["page"], "section": source["section"]} if source else None,
            "paraphrase": owner.get("paraphrase", ""), "paraphrase_origin": "human_interpretation",
        })

    for metric in report.get("metrics", []):
        add(metric, "current", metric.get("current", ""), metric.get("unit"), metric.get("period", ""),
            metric.get("evidence_id", ""), metric.get("current_quote", ""), metric.get("confirmed", False), "amount")
        if metric.get("previous"):
            add(metric, "previous", metric["previous"], metric.get("unit"), metric.get("previous_period", ""),
                metric.get("previous_evidence_id") or metric.get("evidence_id", ""),
                metric.get("previous_quote", ""), metric.get("confirmed", False), "amount")
    for claim in report.get("claims", []):
        add(claim, "statement", claim.get("stated", ""), claim.get("unit") if claim.get("kind") == "amount" else "%" if claim.get("kind") == "growth" else None,
            claim.get("period", ""), claim.get("evidence_id", ""), claim.get("text", ""),
            claim.get("confirmed", False), claim.get("kind"))
    return facts


def present(report):
    report = dict(report)
    # A previous-version conclusion must never masquerade as a provenance-checked result.
    if any(item.get("rule_version") != VERSION for item in report.get("findings", [])):
        report.update(findings=[], status="ready", legacy_notice="旧结论未通过新版摘录校验，已停止展示；请补齐来源并重新核查。")
        report.pop("analyzed_at", None)
    facts = build_ledger(report)
    report["ledger"] = facts
    report["ledger_version"] = VERSION
    referenced = {f["evidence_id"] for f in facts if f["source_location"]}
    report["coverage"] = {
        "entered_claims": len(report.get("claims", [])), "checked_claims": len(report.get("findings", [])),
        "decided_claims": sum(f["status"] in ("consistent", "mismatch") for f in report.get("findings", [])),
        "referenced_segments": len(referenced), "extracted_segments": len(report.get("evidence", [])),
        "document_pages_or_segments": report.get("pages", 0), "ready_facts": sum(f["ready"] for f in facts),
        "total_facts": len(facts), "whole_document_checked": False, "notice": NOTICE,
    }
    return report
