import unittest

from app.core import check_claim, analyze_report


def metric(**updates):
    value = {"id": "revenue", "label": "营业收入", "current": "12000",
             "previous": "10000", "unit": "万元", "scope": "合并",
             "period": "2025年度", "confirmed": True, "evidence_id": "e2"}
    return value | updates


def claim(**updates):
    value = {"id": "c1", "metric_id": "revenue", "kind": "growth",
             "stated": "50", "scope": "合并", "period": "2025年度",
             "text": "营业收入同比增长50%", "evidence_id": "e1"}
    return value | updates


class RulesTest(unittest.TestCase):
    def test_growth_mismatch(self):
        result = check_claim(claim(), metric())
        self.assertEqual(result["status"], "mismatch")
        self.assertEqual(result["actual"], "20.00")
        self.assertIn("10000", result["formula"])

    def test_decimal_rounding(self):
        result = check_claim(claim(stated="16.67"), metric(current="7", previous="6"))
        self.assertEqual(result["status"], "consistent")

    def test_zero_and_negative_baseline_abstain(self):
        for previous in ("0", "-100"):
            self.assertEqual(check_claim(claim(), metric(previous=previous))["status"], "insufficient")

    def test_scope_or_period_mismatch(self):
        self.assertEqual(check_claim(claim(scope="母公司"), metric())["status"], "not_comparable")
        self.assertEqual(check_claim(claim(period="2024年度"), metric())["status"], "not_comparable")

    def test_unconfirmed_and_missing_value(self):
        for item in (metric(confirmed=False), metric(current="")):
            self.assertEqual(check_claim(claim(), item)["status"], "insufficient")

    def test_amount_unit_conversion(self):
        result = check_claim(claim(kind="amount", stated="1.2", unit="亿元"), metric())
        self.assertEqual(result["status"], "consistent")

    def test_unknown_unit_abstains(self):
        self.assertEqual(check_claim(claim(kind="amount", unit="美元"), metric())["status"], "not_comparable")

    def test_direction(self):
        self.assertEqual(check_claim(claim(kind="direction", stated="下降"), metric())["status"], "mismatch")

    def test_invalid_number_is_not_success(self):
        for current in ("NaN", "Infinity", "not-a-number"):
            self.assertEqual(check_claim(claim(), metric(current=current))["status"], "insufficient")

    def test_extreme_exponents_abstain_without_crashing(self):
        result = check_claim(claim(), metric(current="1e9999999999999999999"))
        self.assertEqual(result["status"], "insufficient")

    def test_unsupported_unit_abstains_for_growth_too(self):
        result = check_claim(claim(), metric(unit="美元"))
        self.assertEqual(result["status"], "not_comparable")

    def test_report_rejects_missing_evidence(self):
        report = {"metrics": [metric()], "claims": [claim()], "evidence": []}
        results = analyze_report(report)
        self.assertEqual(results[0]["status"], "insufficient")


if __name__ == "__main__":
    unittest.main()
