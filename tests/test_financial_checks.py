import unittest

from app.cycle_reading import cycle_reading
from app.investment_context import case_from_reading
from app.periodic import assess, extract
from test_cycle_reading import annual
from test_periodic import H1, report as interim_report


def comparison(strong=False):
    report = annual()
    facts = report['diagnosis']['facts']
    facts[-2]['current'] = '14' if strong else '8'
    facts[-1]['current'] = '18' if strong else '4'
    for key, now, before in [('receivables', '21' if strong else '35', '20'),
                             ('inventory', '11' if strong else '18', '10'), ('total_profit', '15', '10')]:
        facts.append(dict(facts[0], id=key, current=now, previous=before))
    return report


def questions(report):
    return {item['id']: item for item in cycle_reading(report)['questions']}


class FinancialChecksTest(unittest.TestCase):
    def test_identical_revenue_and_profit_yet_different_evidence(self):
        weak, strong = comparison(), comparison(True)
        checks = questions(weak)
        self.assertIn('扣非归母净利润减少 1.00 万元', checks['profit_bridge']['detail'])
        self.assertIn('差额增加 6.00 万元', checks['profit_bridge']['detail'])
        self.assertIn('+55.00 个百分点', checks['gap_receivables']['detail'])
        self.assertIn('+60.00 个百分点', checks['gap_inventory']['detail'])
        self.assertIn('0.27 倍', checks['cash_test']['detail'])
        self.assertIn('1.20 倍', questions(strong)['cash_test']['detail'])
        self.assertIn('都没有增加', cycle_reading(weak)['cross_check'])
        self.assertIn('同步增加', cycle_reading(strong)['cross_check'])
        self.assertNotIn('高出', cycle_reading(strong)['cross_check'])
        case = case_from_reading(weak['id'], cycle_reading(weak))
        self.assertTrue(any(row['pages'] == [1] and '0.27 倍' in row['result'] for row in case['checks']))

    def test_no_wrong_scope_or_negative_denominator(self):
        for key, changes in [('statement_revenue', {'previous': '99'}), ('total_profit', {'current': '-2'}),
                             ('total_profit', {'previous': '0'}), ('total_profit', {'evidence_id': 'missing'})]:
            report = comparison()
            next(row for row in report['diagnosis']['facts'] if row['id'] == key).update(changes)
            self.assertNotIn('倍', questions(report)['cash_test']['detail'])

    def test_missing_invalid_or_unverified_input_is_not_zero(self):
        report = comparison()
        changes = {'profit': dict(status='mismatch'), 'inventory': dict(previous='0'),
                   'receivables': dict(period='2024年度'), 'cashflow': dict(page=9)}
        for row in report['diagnosis']['facts']:
            row.update(changes.get(row['id'], {}))
        self.assertNotIn('cross_check', cycle_reading(report))
        self.assertFalse({'gap_receivables', 'gap_inventory', 'profit_bridge', 'cash_test'} & questions(report).keys())

    def test_interim_uses_cumulative_only_and_retains_losses(self):
        report = interim_report('半年度报告', H1)
        report['interim'] = extract(report)
        view = report['interim_view'] = assess(report, [])
        view['rows'] = []
        self.assertIn('半年累计', cycle_reading(report)['scope'])
        self.assertIn('净流出', cycle_reading(report)['cross_check'])
        self.assertNotIn('profit_bridge', questions(report))
        self.assertNotIn('gap_receivables', questions(report))
        view['risky'] = True
        self.assertIsNone(cycle_reading(report))
