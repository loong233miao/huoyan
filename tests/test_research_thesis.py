import unittest

from app.cycle_reading import cycle_reading
from app.investment_context import case_from_reading
from test_cycle_reading import annual
from test_financial_checks import comparison
from test_operating_lenses import add, cash_report, cards


def interim(flow, spending, old_cash=30, old_budget=20):
    period = dict(year=2026, quarter=3, code='000001')
    source = [dict(report_id='q', evidence_id='current', page=1)]
    values = [('revenue', 120, 100), ('cashflow', flow, old_cash), ('capex', spending, old_budget)]
    rows = [dict(key=key, value=str(now), previous=str(old), unit='元', sources=source) for key, now, old in values]
    return dict(id='q', interim=period, evidence=[dict(id='current', page=1, text='累计报表')],
                interim_view=dict(period, cumulative=rows, rows=[]))


class ResearchThesisTests(unittest.TestCase):
    def test_same_deficit_different_explanations(self):
        for flow, spend, message in [(40, 45, '只恢复上期现金效率却不够'), (10, 15, '恢复上期现金效率才够用'),
                                     (25, 30, '单独撤掉任一项')]:
            test = cards(interim(flow, spend))['funding_test']
            self.assertIn(message, test['finding'])
            self.assertIn('还差 5.00 元', test['limit'])
            self.assertEqual(test['scenario'], {'cashflow': str(flow), 'capex': str(spend)})
        self.assertIn('都填不平', cards(interim(-10, 15, old_cash=-5))['funding_test']['finding'])

    def test_counterfactual_with_full_cost_structure(self):
        report = add(annual(), selling=(10, 5), administrative=(3, 3), research=(2, 2), financial=(-1, -1))
        test = cards(report)['margin_test']
        self.assertIn('四费合计增加 5.00 万元', test['evidence'])
        self.assertIn('同比减少 1.00 万元', test['alternative'])
        self.assertIn('9.17 个百分点', test['limit'])
        self.assertNotIn('margin_test', cards(add(report, statement_revenue=(119, 100))))

    def test_removing_payables_changes_conversion_but_not_profit(self):
        weak, strong = cash_report(14), cash_report(5)
        reading = cycle_reading(weak)
        self.assertEqual(reading['thesis'], 'conversion_test')
        self.assertIn('经不起', reading['synthesis']['conclusion'])
        self.assertNotIn('经不起', cycle_reading(strong)['synthesis']['conclusion'])
        checks = cards(weak)
        self.assertIn('8.00 万元', checks['cash_bridge_test']['alternative'])
        self.assertIn('15.00 万元', checks['cash_bridge_test']['alternative'])
        self.assertIn('57.14 元', checks['conversion_test']['alternative'])
        self.assertEqual(case_from_reading(weak['id'], reading)['checks'][0]['pages'], [1, 3])
        weak['bridge']['checks'][0]['ok'] = False
        self.assertNotIn('cash_bridge_test', cards(weak))
        self.assertNotIn('8.00 万元', cards(weak)['conversion_test']['alternative'])

    def test_history_requires_continuous_verified_overlap(self):
        current = comparison(True)
        prior = add(annual(2024, ('100', '90')), cashflow=(11, 15), deducted_profit=(9, 7))
        results = cards(current, [prior])
        self.assertIn('三年扣非', results['earnings_test']['evidence'])
        self.assertIn('两年前', results['conversion_test']['evidence'])
        self.assertIn('r2024', [source['report_id'] for source in results['conversion_test']['sources']])
        for others in ([prior, prior], [add(annual(2024, ('100', '90')), deducted_profit=(8, 7))]):
            self.assertNotIn('三年扣非', cards(current, others)['earnings_test']['evidence'])
            self.assertNotIn('两年前', cards(current, others)['conversion_test']['evidence'])

    def test_same_growth_does_not_imply_same_conversion(self):
        report = add(comparison(True), cashflow=(12, 11))
        self.assertIn('反而更少', cards(report)['conversion_test']['finding'])
        self.assertNotIn('conversion_test', cards(add(report, deducted_profit=(-3, 9))))
        self.assertNotIn('conversion_test', cards(add(report, deducted_profit=(14, 0))))

    def test_nonrecurring_income_has_priority_over_margin_story(self):
        report = comparison()
        reading = cycle_reading(report)
        self.assertEqual(reading['thesis'], 'earnings_test')
        earnings = cards(report)['earnings_test']
        self.assertIn('1.80 万元', earnings['detail'])
        self.assertIn('减少 2.80 万元', earnings['detail'])
        self.assertIn('差额增加 6.00 万元', earnings['detail'])
        self.assertIn('7.50%', earnings['limit'])
        self.assertIn('剔除', reading['synthesis']['conclusion'])

    def test_incomplete_interim_does_not_fabricate_scenarios(self):
        report = interim(10, 30)
        report['interim_view']['cumulative'][2]['yoy_na'] = True
        self.assertNotIn('funding_test', cards(report))
        report['interim_view']['risky'] = True
        self.assertIsNone(cycle_reading(report))
