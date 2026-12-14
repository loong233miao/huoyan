import copy
import unittest

from app import diagnosis
from app.automatic import analyze_automatically


KEY = '''五、主要会计数据和财务指标
2025年 2024年 本年比上年增减 2023年
营业收入（元） 13,000.00 10,000.00 30.00% 8,000.00
归属于上市公司股东的净利润（元） 1,050.00 1,000.00 5.00% 800.00
归属于上市公司股东的扣除非经常性损益的净利润（元） 700.00 900.00 -22.22% 600.00
经营活动产生的现金流量净额（元） 500.00 950.00 -47.37% 750.00
'''
INCOME = '''3、合并利润表
单位：元
项目 2025年度 2024年度
一、营业总收入 13,000.00 10,000.00
其中：营业收入 13,000.00 10,000.00
其中：营业成本 9,100.00 6,000.00
销售费用 500.00 300.00
管理费用 800.00 600.00
研发费用 650.00 500.00
财务费用 -50.00 -100.00
四、净利润（净亏损以“－”号填列） 1,100.00 1,000.00
4、母公司利润表
单位：元
项目 2025年度 2024年度
营业收入 999,999.00 888,888.00
'''
BALANCE = '''1、合并资产负债表
2025年12月31日
单位：元
项目 期末余额 期初余额
应收账款 3,000.00 1,500.00
存货 4,000.00 2,000.00
2、母公司资产负债表
单位：元
应收账款 999,999.00 888,888.00
'''


def sample():
    report = {'source_type': 'pdf', 'evidence': [
        {'id': f'p{i}', 'page': i, 'section': '原文', 'text': text}
        for i, text in enumerate((KEY, INCOME, BALANCE,
            '管理层讨论与分析：研发费用增加主要系新产品开发投入增加。应收账款回收仍需关注。'), 1)]}
    report['automatic'] = analyze_automatically(report)
    return report


class DiagnosisTest(unittest.TestCase):
    def analyze(self, report=None):
        return diagnosis.diagnose(report or sample())

    def test_extracts_consolidated_facts_and_exact_quotes(self):
        result = self.analyze()
        facts = {f['id']: f for f in result['facts']}
        self.assertEqual(facts['cost']['current'], '9100.00')
        self.assertEqual(facts['receivables']['current'], '3000.00')
        self.assertEqual(facts['deducted_profit']['previous'], '900.00')
        self.assertEqual(facts['total_profit']['current'], '1100.00')
        r = sample()
        for f in facts.values():
            if f['current'] is not None:
                e = next(e for e in r['evidence'] if e['id'] == f['evidence_id'])
                self.assertIn(f['quote'], e['text'])

    def test_six_signals_and_reproducible_ratios(self):
        result = self.analyze()
        cards = {c['id']: c for c in result['cards']}
        self.assertEqual(len(cards), 6)
        self.assertEqual(cards['growth']['status'], 'attention')
        self.assertEqual(cards['cash']['status'], 'attention')
        self.assertEqual(cards['receivables']['status'], 'attention')
        self.assertEqual(cards['inventory']['status'], 'attention')
        self.assertEqual(cards['margin']['status'], 'attention')
        self.assertEqual(cards['nonrecurring']['status'], 'attention')
        metrics = {m['id']: m for m in result['indicators']}
        self.assertEqual(metrics['attributable_margin']['current'], '8.08')
        self.assertEqual(metrics['attributable_margin']['previous'], '10.00')
        self.assertEqual(metrics['cash_conversion']['current'], '45.45')
        self.assertEqual(metrics['gross_margin']['current'], '30.00')
        self.assertNotIn('周转天数', str(result))
        self.assertFalse(result['whole_document_checked'])
        self.assertFalse(result['model_connected'])

    def test_keyword_matches_are_not_causal_confirmation(self):
        result = self.analyze()
        self.assertTrue(result['leads'])
        for lead in result['leads']:
            self.assertEqual(lead['kind'], 'keyword_lead')
            self.assertFalse(lead['causality_verified'])
            self.assertIn(lead['quote'], sample()['evidence'][lead['page'] - 1]['text'])
        self.assertTrue(all(c['alternatives'] and c['checks'] for c in result['cards']))

    def test_missing_data_abstains_and_does_not_fill_zero(self):
        r = {'source_type': 'txt', 'evidence': [{'id': 'e1', 'page': 1, 'text': '营业收入增长很多。'}]}
        result = self.analyze(r)
        self.assertTrue(all(c['status'] == 'insufficient' for c in result['cards']))
        self.assertTrue(all(f['current'] is None for f in result['facts']))
        self.assertEqual(result['attention_count'], 0)

    def test_negative_profit_and_zero_revenue_do_not_imply_growth(self):
        r = sample()
        r['evidence'][0]['text'] = KEY.replace('1,050.00 1,000.00', '1,050.00 -1,000.00')
        r['automatic'] = analyze_automatically(r)
        card = next(c for c in self.analyze(r)['cards'] if c['id'] == 'growth')
        self.assertEqual(card['status'], 'insufficient')
        r = sample()
        r['evidence'][0]['text'] = KEY.replace('13,000.00 10,000.00', '0.00 0.00')
        r['automatic'] = analyze_automatically(r)
        self.assertEqual(next(c for c in self.analyze(r)['cards'] if c['id'] == 'growth')['status'], 'insufficient')

    def test_currency_and_extra_columns_rejected(self):
        for text in (INCOME.replace('单位：元', '单位：美元'),
                     INCOME.replace('9,100.00 6,000.00', '9,100.00 6,000.00 5,000.00'),
                     INCOME.replace('2025年度 2024年度', '2025年度 2023年度')):
            r = sample()
            r['evidence'][1]['text'] = text
            f = next(f for f in self.analyze(r)['facts'] if f['id'] == 'cost')
            self.assertIsNone(f['current'])

    def test_shanghai_consolidated_tables_with_note_column(self):
        r = sample()
        r['evidence'][1]['text'] = INCOME.replace('单位：元', '单位：元 币种：人民币').replace(
            '项目 2025年度', '项目 附注 2025年度').replace('营业成本 9,100', '营业成本 七、61 9,100')
        r['evidence'][2]['text'] = BALANCE.replace('项目 期末余额 期初余额',
            '项目 附注 2025年12月31日 2024年12月31日').replace('应收账款 3,000', '应收账款 七、5 3,000')
        facts = {f['id']: f for f in self.analyze(r)['facts']}
        self.assertEqual(facts['cost']['current'], '9100.00')
        self.assertEqual(facts['receivables']['current'], '3000.00')
        self.assertIn('七、61', facts['cost']['quote'])

    def test_conflicting_consolidated_tables_abstain(self):
        r = sample()
        e = copy.deepcopy(r['evidence'][1])
        e.update(id='p9', page=9, text=INCOME.replace('9,100.00', '9,900.00'))
        r['evidence'].append(e)
        f = next(f for f in self.analyze(r)['facts'] if f['id'] == 'cost')
        self.assertIsNone(f['current'])
        self.assertIn('冲突', f['reason'])

    def test_continuation_keeps_unit_but_parent_section_stops_it(self):
        r = sample()
        r['evidence'][1]['text'] = INCOME.split('销售费用')[0]
        r['evidence'].insert(2, {'id': 'p21', 'page': 21, 'text': '销售费用 500.00 300.00\n4、母公司利润表\n管理费用 999.00 888.00'})
        facts = {f['id']: f for f in self.analyze(r)['facts']}
        self.assertEqual(facts['selling']['current'], '500.00')
        self.assertIsNone(facts['administrative']['current'])

    def test_statement_revenue_conflict_blocks_cross_table_combination(self):
        r = sample()
        r['evidence'][1]['text'] = INCOME.replace('13,000.00', '14,000.00')
        result = self.analyze(r)
        self.assertEqual(next(c for c in result['cards'] if c['id'] == 'margin')['status'], 'insufficient')
        self.assertIn('口径', ' '.join(result['limitations']))

    def test_no_false_slowdown_or_share_price_forecast(self):
        result = self.analyze()
        self.assertIn('两期', ' '.join(result['limitations']))
        self.assertIn('股价', result['notice'])
        for card in result['cards']:
            self.assertNotIn('即将下跌', card['conclusion'])
            self.assertNotIn('周期末期', card['conclusion'])

    def test_profit_continuation_ignores_nested_profit_rows(self):
        r = sample()
        r['evidence'][1]['text'] = INCOME.split('四、净利润')[0]
        r['evidence'].insert(2, {'id': 'p22', 'page': 22, 'text': '''五、净利润（净亏损以“－”号填列） 1,100.00 1,000.00
（一）按经营持续性分类
1.持续经营净利润（净亏损以“－”号填列） 1,000.00 900.00
4、母公司利润表'''})
        fact = next(f for f in self.analyze(r)['facts'] if f['id'] == 'total_profit')
        self.assertEqual(fact['current'], '1100.00')

    def test_balance_headers_must_be_supported_and_ordered(self):
        for header in ('项目 期初余额 期末余额', '项目 2025年12月31日 2023年12月31日', '项目 上年末 本年末'):
            r = sample()
            r['evidence'][2]['text'] = BALANCE.replace('项目 期末余额 期初余额', header)
            f = next(f for f in self.analyze(r)['facts'] if f['id'] == 'receivables')
            self.assertIsNone(f['current'])

    def test_explicit_foreign_currency_overrides_bare_yuan(self):
        for i, key in ((1, 'cost'), (2, 'receivables')):
            r = sample()
            r['evidence'][i]['text'] = r['evidence'][i]['text'].replace('单位：元', '币种：美元\n单位：元')
            f = next(f for f in self.analyze(r)['facts'] if f['id'] == key)
            self.assertIsNone(f['current'])

    def test_huge_amount_is_missing_not_server_error(self):
        r = sample()
        r['evidence'][1]['text'] = INCOME.replace('9,100.00', '9' * 40 + '.00')
        f = next(f for f in self.analyze(r)['facts'] if f['id'] == 'cost')
        self.assertIsNone(f['current'])

    def test_large_but_bounded_ratio_can_be_formatted(self):
        r = sample()
        r['evidence'][2]['text'] = BALANCE.replace('3,000.00', '999999999999999999999999.00')
        r['evidence'][0]['text'] = KEY.replace('13,000.00', '0.01')
        r['automatic'] = analyze_automatically(r)
        result = self.analyze(r)
        self.assertIsNotNone(next(m for m in result['indicators'] if m['id'] == 'receivables_share')['current'])

    def test_substring_row_name_is_not_the_target_metric(self):
        r = sample()
        r['evidence'][2]['text'] = BALANCE.replace('应收账款', '其他应收账款')
        self.assertIsNone(next(f for f in self.analyze(r)['facts'] if f['id'] == 'receivables')['current'])


if __name__ == '__main__':
    unittest.main()
