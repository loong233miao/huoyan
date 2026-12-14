def demo_report():
    report = {
        "id": "demo-huoyan-2025", "name": "澄川制造 · 2025 年度报告", "company": "澄川制造",
        "year": "2025", "synthetic": True, "pages": 128, "filename": None,
        "description": "自拟公司与合成数据，仅用于体验核查流程，不代表真实企业披露。",
        "metrics": [
            {"id": "revenue", "label": "营业收入", "current": "128640", "previous": "105000", "unit": "万元", "scope": "合并", "period": "2025年度", "confirmed": True, "evidence_id": "e2"},
            {"id": "profit", "label": "归母净利润", "current": "8640", "previous": "9600", "unit": "万元", "scope": "合并", "period": "2025年度", "confirmed": True, "evidence_id": "e4"},
            {"id": "cashflow", "label": "经营现金流净额", "current": "7200", "previous": "6800", "unit": "万元", "scope": "合并", "period": "2025年度", "confirmed": True, "evidence_id": "e6"},
            {"id": "cost", "label": "营业成本", "current": "92500", "previous": "75300", "unit": "万元", "scope": "合并", "period": "2025年度", "confirmed": True, "evidence_id": "e2"},
        ],
        "claims": [
            {"id": "c1", "metric_id": "revenue", "kind": "growth", "stated": "28.6", "scope": "合并", "period": "2025年度", "text": "报告期内，公司实现营业收入128,640万元，同比增长28.6%。", "evidence_id": "e1"},
            {"id": "c2", "metric_id": "profit", "kind": "direction", "stated": "增长", "scope": "合并", "period": "2025年度", "text": "随着产品结构优化，报告期内归属于母公司股东的净利润实现增长。", "evidence_id": "e3"},
            {"id": "c3", "metric_id": "cashflow", "kind": "growth", "stated": "5.88", "scope": "合并", "period": "2025年度", "text": "经营活动产生的现金流量净额同比增长5.88%。", "evidence_id": "e5"},
        ],
        "evidence": [
            {"id": "e1", "page": 18, "section": "管理层讨论与分析 / 经营情况", "text": "报告期内，公司实现营业收入128,640万元，同比增长28.6%。本段为故意植入数值差异的合成陈述。"},
            {"id": "e2", "page": 72, "section": "财务报告 / 合并利润表", "text": "单位：万元；范围：合并。营业收入：2025年128,640，2024年105,000。营业成本：2025年92,500，2024年75,300。比较期口径一致（合成样例设定）。"},
            {"id": "e3", "page": 21, "section": "管理层讨论与分析 / 盈利能力", "text": "随着产品结构优化，报告期内归属于母公司股东的净利润实现增长。本段为故意植入方向差异的合成陈述。"},
            {"id": "e4", "page": 73, "section": "财务报告 / 归母净利润", "text": "单位：万元；范围：合并。归属于母公司股东的净利润：2025年8,640，2024年9,600。"},
            {"id": "e5", "page": 24, "section": "管理层讨论与分析 / 现金流", "text": "经营活动产生的现金流量净额同比增长5.88%。"},
            {"id": "e6", "page": 76, "section": "财务报告 / 合并现金流量表", "text": "单位：万元。经营活动产生的现金流量净额：2025年7,200，2024年6,800。"},
            {"id": "e7", "page": 98, "section": "财务附注 / 成本与利润变化", "text": "新产线投产增加折旧与研发支出，影响本期利润。本解释为合成材料，只提供背景，不能消除陈述方向与报表数字的差异。"},
        ], "findings": [], "status": "ready", "created_at": "",
    }
    # These bindings belong only to this explicitly synthetic, curated example.
    quotes = {
        "revenue": "营业收入：2025年128,640，2024年105,000。",
        "profit": "归属于母公司股东的净利润：2025年8,640，2024年9,600。",
        "cashflow": "经营活动产生的现金流量净额：2025年7,200，2024年6,800。",
        "cost": "营业成本：2025年92,500，2024年75,300。",
    }
    for metric in report["metrics"]:
        metric.update(current_quote=quotes[metric["id"]], previous_quote=quotes[metric["id"]],
                      previous_period="2024年度", paraphrase="人工编写的合成演示，不是模型解读。")
    for claim in report["claims"]:
        claim["confirmed"] = True
    return report
