import unittest
from decimal import Decimal

from app.bridge import build_bridge

HEAD = ('55、现金流量表补充资料\n（1） 现金流量表补充资料\n单位：元\n补充资料 本期金额 上期金额\n'
        '1．将净利润调节为经营活动现金流量\n')
PAGE1 = HEAD + ('净利润 1,000.00 800.00\n加：资产减值准备 50.00 40.00\n'
                '固定资产折旧、油气资产折\n耗、生产性生物资产折旧 100.00 90.00\n使用权资产折旧\n')
PAGE2 = ('公司 2025 年年度报告全文\n- 147 -\n无形资产摊销 10.00 10.00\n'
         '固定资产报废损失（收益以\n“－”号填列） 5.00\n'
         '财务费用（收益以“－”号填\n列） -20.00 10.00\n'
         '存货的减少（增加以“－”号\n填列） -600.00 -300.00\n'
         '经营性应收项目的减少（增加\n以“－”号填列） -200.00 -100.00\n'
         '经营性应付项目的增加（减少\n以“－”号填列） 400.00 100.00\n'
         '其他 5.00 5.00\n经营活动产生的现金流量净额 750.00 655.00\n'
         '2．不涉及现金收支的重大投资和筹资活动\n现金的期末余额 9,999.00 8,888.00\n')


def report(*pages):
    return {'evidence': [{'id': f'p{i}', 'page': i, 'section': '原文', 'text': t} for i, t in enumerate(pages, 146)]}


class BridgeTest(unittest.TestCase):
    def test_cross_page_wrapped_rows_reconcile(self):
        b = build_bridge(report(PAGE1, PAGE2))
        self.assertEqual(b['status'], 'balanced')
        rows = {r['id']: r for r in b['rows']}
        self.assertEqual(rows['depreciation']['current'], '100.00')
        self.assertEqual(rows['inventory']['page'], 147)
        self.assertIsNone(rows['rou_depreciation']['current'], 'blank rows stay blank, never zero')
        self.assertEqual(b['total']['current'], '750.00')
        self.assertEqual(b['residual'], {'current': '0.00', 'previous': '0.00'})

    def test_single_value_row_column_is_decided_by_reconciliation_only(self):
        rows = {r['id']: r for r in build_bridge(report(PAGE1, PAGE2))['rows']}
        # 1000+50+100+10+5-20-600-200+400+5 = 750, so the lone 5.00 must belong to the current period.
        self.assertEqual(rows['scrap_loss']['current'], '5.00')
        self.assertIsNone(rows['scrap_loss']['previous'])
        self.assertEqual(rows['scrap_loss']['column_by'], 'reconciliation')

    def test_unbalanced_table_stops_interpretation(self):
        b = build_bridge(report(PAGE1, PAGE2.replace('其他 5.00 5.00', '其他 9.00 5.00')))
        self.assertEqual(b['status'], 'unbalanced')
        self.assertEqual(b['insights'], [])
        self.assertIn('停止解读', b['reason'])

    def test_ambiguous_single_values_are_not_forced(self):
        page2 = PAGE2.replace('其他 5.00 5.00', '其他 7.00').replace('750.00 655.00', '757.00 657.00')
        page2 = page2.replace('无形资产摊销 10.00 10.00', '无形资产摊销 10.00 10.00\n长期待摊费用摊销 2.00')
        b = build_bridge(report(PAGE1, page2))
        self.assertNotEqual(b['status'], 'balanced')

    def test_unit_scaling_and_missing_table(self):
        b = build_bridge(report(PAGE1.replace('单位：元', '单位：万元'), PAGE2))
        self.assertEqual(b['total']['current'], '7500000.00')
        self.assertEqual(build_bridge(report('利润表 营业收入 1.00 2.00'))['status'], 'missing')
        no_unit = build_bridge(report(PAGE1.replace('单位：元\n', ''), PAGE2))
        self.assertEqual(no_unit['status'], 'missing')
        self.assertIn('单位', no_unit['reason'])

    def test_insights_are_formula_backed_and_cross_checks_run(self):
        b = build_bridge(report(PAGE1, PAGE2), (Decimal('1000.00'), Decimal('800.00')), (Decimal('750.00'), Decimal('655.00')))
        self.assertTrue(all(c['ok'] for c in b['checks']))
        ids = {i['id']: i for i in b['insights']}
        self.assertIn('75.0%', ids['conversion']['body'])
        self.assertIn('formula', ids['occupied'])
        mismatch = build_bridge(report(PAGE1, PAGE2), (Decimal('999.00'), Decimal('800.00')))
        self.assertFalse(mismatch['checks'][1]['ok'])
        text = str(b)
        for banned in ('买入', '卖出', '造假', '股价'):
            self.assertNotIn(banned, text)


if __name__ == '__main__':
    unittest.main()
