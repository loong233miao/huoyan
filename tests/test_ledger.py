import unittest

from app.core import analyze_report
from app.demo import demo_report
from app.ledger import present


class LedgerTest(unittest.TestCase):
    def report(self):
        report = demo_report()
        report['metrics'][0].update(current_quote='营业收入：2025年128,640，2024年105,000。',
                                    previous_quote='营业收入：2025年128,640，2024年105,000。',
                                    previous_period='2024年度')
        report['claims'][0]['confirmed'] = True
        return report

    def test_fact_chain_is_attached_to_finding(self):
        finding = analyze_report(self.report())[0]
        self.assertEqual(finding['rule_version'], 'ledger-v1')
        self.assertEqual(len(finding['fact_ids']), 3)
        self.assertEqual(len(finding['evidence_ids']), len(set(finding['evidence_ids'])))

    def test_absent_or_fabricated_excerpt_blocks_computation(self):
        for quote in ('', '营业收入128,641万元。', '营业收入128,640万元。'):
            report = self.report()
            report['metrics'][0]['current_quote'] = quote
            finding = analyze_report(report)[0]
            self.assertEqual(finding['status'], 'insufficient')
            self.assertIsNone(finding['actual'])
            self.assertEqual(finding['formula'], '—')
            self.assertEqual(finding['metric']['id'], 'revenue')

    def test_whitespace_only_normalization_is_allowed(self):
        report = self.report()
        report['metrics'][0]['current_quote'] = '营业收入：2025年128,640，\n 2024年105,000。'
        self.assertEqual(analyze_report(report)[0]['status'], 'mismatch')

    def test_numeric_substring_cannot_support_another_value(self):
        report = self.report()
        report['metrics'][0]['current'] = '28640'
        self.assertEqual(analyze_report(report)[0]['status'], 'insufficient')

    def test_claim_value_must_appear_in_original_text(self):
        report = self.report()
        report['claims'][0]['stated'] = '22.51'
        self.assertEqual(analyze_report(report)[0]['status'], 'insufficient')

    def test_missing_claim_confirmation_abstains(self):
        report = self.report()
        report['claims'][0].pop('confirmed', None)
        self.assertEqual(analyze_report(report)[0]['status'], 'insufficient')

    def test_previous_can_use_separate_source(self):
        report = self.report()
        report['evidence'].append({'id': 'prior', 'page': 70, 'section': '比较期', 'text': '2024年度营业收入105,000万元。'})
        report['metrics'][0].update(previous_evidence_id='prior', previous_quote='2024年度营业收入105,000万元。')
        finding = analyze_report(report)[0]
        self.assertEqual(finding['status'], 'mismatch')
        self.assertIn('prior', finding['evidence_ids'])
        report['metrics'][0]['previous_evidence_id'] = 'missing'
        self.assertEqual(analyze_report(report)[0]['status'], 'insufficient')

    def test_legacy_metric_is_not_silently_certified(self):
        report = self.report()
        report['metrics'][0].pop('current_quote')
        self.assertEqual(analyze_report(report)[0]['status'], 'insufficient')

    def test_previous_period_required_except_amount(self):
        report = self.report()
        report['metrics'][0]['previous_period'] = ''
        self.assertEqual(analyze_report(report)[0]['status'], 'insufficient')
        report['claims'][0].update(kind='amount', stated='128640', unit='万元')
        self.assertEqual(analyze_report(report)[0]['status'], 'consistent')

    def test_legacy_results_are_hidden_without_inventing_quotes(self):
        report = self.report()
        report['metrics'][0].pop('current_quote')
        report.update(findings=[{'status': 'mismatch'}], status='analyzed', analyzed_at='old')
        result = present(report)
        self.assertEqual(result['findings'], [])
        self.assertNotIn('analyzed_at', result)
        self.assertFalse(result['ledger'][0]['ready'])
        self.assertIn('旧结论', result['legacy_notice'])

    def test_number_match_is_not_semantic_confirmation(self):
        report = self.report()
        report['metrics'][0].update(current_quote='营业成本：2025年92,500，2024年75,300。', current='92500', confirmed=False)
        fact = present(report)['ledger'][0]
        self.assertTrue(fact['quote_matched'])
        self.assertTrue(fact['value_present'])
        self.assertFalse(fact['ready'])

    def test_percentage_requires_percent_sign(self):
        report = self.report()
        report['claims'][0]['stated'] = '128640'
        self.assertEqual(analyze_report(report)[0]['status'], 'insufficient')


if __name__ == '__main__':
    unittest.main()
