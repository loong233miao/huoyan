import unittest

from app.annual_comparison import Incomparable, annual_pairs, pair, replay
from scripts.evaluate_business import evaluate


class EvaluateBusinessTest(unittest.TestCase):
    def test_adjusted_column_requires_matching_disclosed_rate(self):
        header = '单位：元 2024年 2023年 本年比上年增减 2022年\n'
        for line in ['调整后 调整前\n营业收入 120 100 80 20.00 55',
                     '调整前 调整后 调整后 调整前 调整后\n营业收入 120 80 100 20.00% 55 56',
                     '重述后 重述前 重述后 重述前\n营业收入 120 100 80 20.00 55 56']:
            self.assertEqual(pair(header+line,2024,'营业收入'),(120,100))
            self.assertIsNone(pair(header+line.replace('20.00','50.00'),2024,'营业收入'))
        self.assertIsNone(pair(header+'重述后 重述前\n营业收入 120 100 20.00 55 55',2024,'营业收入'))

    def test_time_split_and_abstention(self):
        calls = []
        docs = {(code, year): dict(code=code, year=year, date=f'{year+1}-04-20', issuer=code,
                                   title='年度报告', document_id=str(year))
                for code in ['600001', '600002', '600003', '600004'] for year in [2024, 2025]}
        docs['600003', 2024]['title'] = '年度报告（更正后）'
        docs['600004', 2024]['date'] = '2026-04-20'
        docs['600002', 2025]['issuer'] = 'other'

        def reader(doc):
            calls.append(doc['year'])
            return dict(revenue=(100, 80), core=(10, 11) if doc['year'] == 2024 else (9, 10), cash=(9, 8)), 7

        result = evaluate(docs, 2024, ['600001', '600002', '600003', '600004'], reader)
        self.assertEqual(calls, [2024, 2024, 2025])
        self.assertEqual(result['evaluated'], 1)
        self.assertEqual(result['scores']['revenue']['false_positive'], 1)
        self.assertEqual(result['scores']['joint']['correct'], 1)
        self.assertEqual(sum(result['excluded'].values()), 3)

    def test_reject_ambiguous_headers(self):
        page = '单位：元 2024年 2023年\n营业收入 1,000.50 900.25 11%'
        self.assertEqual(pair(page, 2024, '营业收入'), (1000.5, 900.25))
        self.assertIsNone(pair(page.replace('2023年', '2023年 调整前'), 2024, '营业收入'))
        self.assertIsNone(pair(page.replace('2023年', '2022年'), 2024, '营业收入'))
        self.assertIsNone(pair(page + '\n营业收入 800 900', 2024, '营业收入'))
        self.assertIsNone(pair(page.replace('单位：元', ''), 2024, '营业收入'))
        self.assertIsNone(pair(page.replace('营业收入', '其中营业收入'), 2024, '营业收入'))
        self.assertIsNone(pair(page.replace('2023年', '2023年 重述后 重述前'), 2024, '营业收入'))
        self.assertEqual(pair('2024年 2023年\n营业收入（千元） 28 −10', 2024, '营业收入'), (28000, -10000))

    def test_conflicting_comparison_base_is_excluded(self):
        docs = {('600001', year): dict(code='600001', year=year, date=f'{year+1}-04-20', issuer='same',
                                        title='年度报告', document_id=str(year)) for year in (2024, 2025)}
        result = evaluate(docs, 2024, ['600001'], lambda doc: (dict(revenue=(100, 80), core=(10, 8), cash=(9, 8)), 7))
        self.assertEqual(result['evaluated'], 0)
        self.assertEqual(result['skipped']['600001'], '后期扣非同期基数不一致')

    def test_same_page_and_replay(self):
        page = ('主要会计数据 2024年 2023年\n营业收入（千元） 100 80\n'
                '归属于上市公司股东的扣除非\n经常性损益的净利润（千元） 8 7\n经营活动产生的现金流量净额（千元） 7 9')
        prior, number = annual_pairs(['', page], 2024)
        self.assertEqual(number, 2)
        self.assertEqual(prior['core'], (8000, 7000))
        with self.assertRaises(Incomparable):
            annual_pairs([page.replace('2023年', '2023年 调整前 调整后')], 2024)
        docs = [dict(year=year, date=f'{year+1}-04-20', title='年度报告') for year in (2025, 2024)]
        latest = dict(revenue=(90000, 100000), core=(10000, 8000), cash=(2000, 7000))
        reports = [dict(year=doc['year'], pairs=values, pair_page=number, url='pdf')
                   for doc, values in zip(docs, (latest, prior))]
        result = replay(docs, reports)
        self.assertTrue(result['revenue'] and result['actual'])
        self.assertFalse(result['joint'])
        self.assertEqual((result['scale'], result['margin']), (-800, 2800))
        latest['core'] = (10000, 9000)
        self.assertIn('基数不一致', replay(docs, reports)['reason'])
        docs[1]['title'] += '（更正）'
        self.assertIn('更新', replay(docs, reports)['reason'])
