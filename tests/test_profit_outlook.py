import unittest

from app.cycle_reading import cycle_reading
from app.investment_context import case_from_reading
from test_cycle_reading import annual
from test_operating_lenses import add


def stalled():
    return add(annual(cost=('102', '80')), profit=(10, 10), deducted_profit=(9, 9))


def question(reading, key):
    return next(row for row in reading['questions'] if row['id'] == key)


class OutlookTests(unittest.TestCase):
    def test_review_recalculates_floor_with_actual_sales_without_lookahead(self):
        prior = add(annual(2024, ('100', '80')), profit=(10, 10), deducted_profit=(9, 9))
        current = add(annual(revenue=('80', '100')), profit=(9, 10), deducted_profit=(8, 9))
        review = question(cycle_reading(current, [prior]), 'profit_review')
        self.assertIn('12.50%', review['detail'])
        self.assertIn('11.25%', review['detail'])
        self.assertIn('收入收缩', review['detail'])
        self.assertIn('利润率回升', review['detail'])
        self.assertEqual({item['report_id'] for item in review['sources']}, {'r2024', 'r2025'})
        add(current, profit=(11, 10))
        self.assertIn('修复', question(cycle_reading(current, [prior]), 'profit_review')['detail'])
        add(current, profit=(11, 9))
        self.assertNotIn('profit_review', str(cycle_reading(current, [prior])))
        self.assertNotIn('profit_review', str(cycle_reading(prior, [current])))

    def test_two_years_only_on_matched_profit_and_revenue(self):
        prior = add(annual(2024, ('100', '80')), profit=(10, 10), deducted_profit=(9, 9))
        current = stalled()
        result = cycle_reading(current, [prior])
        self.assertIn('连续两年', result['title'])
        self.assertIn('增收不增利', result['title'])
        self.assertIn('议价', result['detail'])
        self.assertIn('0.00 元', question(result, 'pricing')['detail'])
        self.assertIn('10.00%', question(result, 'pricing')['detail'])
        self.assertIn('8.33%', question(result, 'pricing')['detail'])
        self.assertIn('现金', question(result, 'pricing')['detail'])
        self.assertIn('上年', question(result, 'pricing')['detail'])
        self.assertTrue(case_from_reading('r2025', result)['checks'][0]['prior_pages'])
        for peers in ([], [prior, prior], [add(annual(2024, ('100', '80')), profit=(11, 10))],
                      [add(annual(2024, ('100', '80')), profit=(10, 5))]):
            self.assertNotIn('连续两年', cycle_reading(current, peers)['title'])

    def test_next_comparable_year_has_testable_floor_and_distinct_scenarios(self):
        result = cycle_reading(stalled())
        outlook = question(result, 'outlook')
        self.assertIn('6.94%', outlook['detail'])
        self.assertIn('12.00 万元', outlook['detail'])
        self.assertIn('9.60 万元', outlook['detail'])
        self.assertIn('6.94%', result['watch'])
        self.assertIn('2026 年', result['watch'])
        self.assertIn('1.39 个百分点', result['watch'])
        self.assertIn('股价', outlook['limit'])
        self.assertIn('压力', outlook['detail'])
        self.assertEqual(result['market_reference'], {'profit_yuan': '100000'})

    def test_unit_price_falling_faster_than_cost_is_not_a_mix_proof(self):
        row = dict(name='零件', revenue='1080000', cost='864000', growth='8', cost_growth='23.43',
                   margin='20', delta='-10', report_id='r2025', evidence_id='table', page=1)
        result = cycle_reading(stalled(), products=[row])
        self.assertIn('以价换量', result['detail'])
        self.assertIn('单位毛利', result['detail'])
        self.assertIn('结构', question(result, 'pricing')['limit'])
        self.assertNotIn('以价换量', str(cycle_reading(stalled(), products=[row | dict(name='配件')])))
        cheaper = row | dict(cost='648000', cost_growth='-7.43', margin='40', delta='10')
        self.assertIn('单位毛利没有下降', cycle_reading(stalled(), products=[cheaper])['detail'])

    def test_margin_holds_selling_cost_is_a_different_explanation(self):
        report = add(annual(cost=('96', '80')), profit=(10, 10), deducted_profit=(9, 9),
                     selling=(9, 4), administrative=(1, 1), research=(1, 1), financial=(0, 0))
        result = cycle_reading(report)
        self.assertIn('销售费用', result['detail'])
        self.assertIn('四费率', question(result, 'pricing')['detail'])
        self.assertIn('获客', result['watch'])
        self.assertNotIn('议价能力下降', result['title'])

    def test_two_pressures_are_not_reduced_to_a_single_cause(self):
        report = add(stalled(), selling=(12, 5), administrative=(0, 0), research=(0, 0), financial=(0, 0))
        result = cycle_reading(report)
        self.assertIn('毛利率下降', result['detail'])
        self.assertIn('四费率上升', result['detail'])
        self.assertIn('回落', result['watch'])
        self.assertIn('利润承压', result['detail'])
        weaker = add(stalled(), profit=(10.2, 10), deducted_profit=(9.1, 9))
        self.assertIn('近乎持平', cycle_reading(weaker)['title'])

    def test_recurring_profit_splits_the_same_headline_and_handles_losses(self):
        good = cycle_reading(add(stalled(), deducted_profit=(12, 9)))
        self.assertIn('扣非增长', good['detail'])
        weak = cycle_reading(add(stalled(), profit=(12, 10), deducted_profit=(7, 9)))
        self.assertIn('扣非', weak['title'])
        self.assertIn('7.00 万元', weak['detail'])
        self.assertIn('扣非', question(weak, 'outlook')['detail'])
        loss = cycle_reading(add(stalled(), profit=(-1, 10), deducted_profit=(-2, 9)))
        self.assertIn('转亏', loss['title'])
        self.assertIn('扭亏', question(loss, 'outlook')['detail'])
        self.assertNotIn('利润增长', question(loss, 'outlook')['detail'])

    def test_no_false_flat_for_fast_profit_or_negative_base(self):
        for report in (annual(), add(stalled(), profit=(17, 10), deducted_profit=(15, 9)),
                       add(stalled(), profit=(-1, -2), deducted_profit=(2, -1)),
                       add(stalled(), revenue=(99, 100)), add(stalled(), revenue=(101, 100), profit=(11, 10), deducted_profit=(11, 9))):
            self.assertFalse({'pricing','outlook'} & {row['id'] for row in cycle_reading(report)['questions']})
        lag = cycle_reading(add(annual(revenue=('150','100')), profit=(12,10), deducted_profit=(11,9)))
        self.assertNotIn('增收不增利', lag['title'])
        self.assertIn('增速', question(lag, 'pricing')['detail'])

    def test_only_revenue_and_profit_still_work_for_interim_without_leaking_single_quarter(self):
        period = dict(year=2026, quarter=3, code='000001')
        rows = [dict(key=key, value=str(value), previous=str(old), unit='元',
                     sources=[dict(report_id='q', page=1, evidence_id='p')])
                for key, value, old in [('revenue', 120, 100), ('profit', 10, 10)]]
        report = dict(id='q', evidence=[dict(id='p', page=1, text='合并报表')], interim=period,
                      interim_view=dict(period, cumulative=rows, rows=[rows[0] | dict(value='5')]))
        result = cycle_reading(report)
        self.assertIn('增收不增利', result['title'])
        self.assertIn('前三季度累计', question(result, 'outlook')['detail'])
        self.assertIn('缺少', result['detail'])
        rows[1]['yoy_na'] = True
        self.assertIsNone(cycle_reading(report))
        rows[1].pop('yoy_na')
        report['evidence'][0]['method'] = 'ocr'
        self.assertIsNone(cycle_reading(report))
