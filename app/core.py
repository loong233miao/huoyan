from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

UNITS = {"元": Decimal(1), "万元": Decimal(10000), "亿元": Decimal(100000000)}


def number(value):
    result = Decimal(str(value).replace(",", "").strip())
    if not result.is_finite() or (result and abs(result.adjusted()) > 24):
        raise InvalidOperation
    return result


def check_claim(claim, metric):
    result = {"id": claim["id"], "claim": claim, "metric": metric,
              "status": "insufficient", "actual": None, "formula": "—",
              "reason": "缺少已确认的可比数据，暂不作判断。", "rule": "R02 同比核对"}
    if not metric or not metric.get("confirmed"):
        return result
    if any(not claim.get(k) or not metric.get(k) for k in ("scope", "period")):
        return result
    if any(claim[k] != metric[k] for k in ("scope", "period")):
        return result | {"status": "not_comparable", "reason": "陈述与指标的合并范围或报告期间不一致。"}
    if metric.get("unit") not in UNITS:
        return result | {"status": "not_comparable", "reason": "当前仅支持人民币元、万元、亿元，其他单位不进行核对。"}
    try:
        current = number(metric["current"])
        kind = claim.get("kind")
        if kind == "amount":
            result["rule"] = "R01 金额核对"
            unit = claim.get("unit", metric.get("unit"))
            if unit not in UNITS or metric.get("unit") not in UNITS:
                return result | {"status": "not_comparable", "reason": "币种/单位不受支持，不能直接比较。"}
            actual = current * UNITS[metric["unit"]] / UNITS[unit]
            expected = number(claim["stated"])
            tolerance = Decimal("0.01")
            result["formula"] = f"{current} {metric['unit']} = {actual} {unit}"
        else:
            previous = number(metric["previous"])
            if previous <= 0:
                return result | {"reason": "基期为零或负数，不使用普通同比公式；需人工复核。"}
            growth = (current - previous) / previous * 100
            result["formula"] = f"({current} − {previous}) ÷ {previous} × 100% = {growth.quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)}%"
            actual = growth
            if kind == "direction":
                result["rule"] = "R03 方向核对"
                direction = "增长" if growth > 0 else "下降" if growth < 0 else "持平"
                if claim["stated"] not in ("增长", "下降", "持平"):
                    return result | {"reason": "不支持的方向陈述。"}
                ok = direction == claim["stated"]
                return result | {"status": "consistent" if ok else "mismatch", "actual": direction,
                                 "reason": "陈述方向与可比数据一致。" if ok else "同指标、同期间的陈述方向与数据相反。"}
            if kind != "growth":
                return result | {"reason": "此陈述类型暂不支持自动核对。"}
            expected = number(claim["stated"])
            tolerance = Decimal("0.05")
        ok = abs(actual - expected) <= tolerance
        return result | {"status": "consistent" if ok else "mismatch",
                         "actual": str(actual.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)),
                         "reason": "在当前规则与披露精度容差内，陈述与数据一致。" if ok else "陈述值与同口径计算结果不一致，建议回查披露原文。"}
    except (InvalidOperation, ValueError, TypeError, KeyError):
        return result | {"reason": "数值为空、格式不正确或字段缺失，请先校正指标。"}


def analyze_report(report):
    from app.ledger import VERSION, build_ledger

    metrics = {m["id"]: m for m in report.get("metrics", [])}
    evidence = {e["id"]: e for e in report.get("evidence", [])}
    facts = {f["id"]: f for f in build_ledger(report)}
    findings = []
    for claim in report.get("claims", []):
        metric = metrics.get(claim.get("metric_id"))
        ids = [f'claim:{claim["id"]}:statement', f'metric:{claim.get("metric_id")}:current']
        if claim.get("kind") != "amount":
            ids.append(f'metric:{claim.get("metric_id")}:previous')
        problems = [issue for fid in ids for issue in (facts[fid]["issues"] if fid in facts else ["缺少必要事实记录"])]
        finding = check_claim(claim, None if problems else metric)
        if problems:
            finding.update(metric=metric, reason="证据链未就绪：" + "；".join(dict.fromkeys(problems)) + "。")
        finding.update(fact_ids=ids, rule_version=VERSION, origin="calculated")
        finding["evidence_ids"] = list(dict.fromkeys(facts[fid]["evidence_id"] for fid in ids if fid in facts and facts[fid]["evidence_id"] in evidence))
        findings.append(finding)
    return findings
