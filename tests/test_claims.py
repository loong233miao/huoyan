import unittest

from app.claims import check_claim


def fact(fid, current, previous, page=7):
    return {'id': fid, 'label': fid, 'current': current, 'previous': previous, 'unit': '元', 'page': page, 'evidence_id': f'p{page}'}


def report(revenue=('200', '100'), profit=('105', '100')):
    return {
        'profile': {'audit': {'value': '标准的无保留意见', 'page': 90, 'evidence_id': 'p90'}},
        'diagnosis': {
            'facts': [fact('revenue', *revenue), fact('profit', *profit), fact('deducted_profit', '100', '95'),
                      fact('cashflow', '40', '90'), fact('total_profit', '110', '100'),
                      fact('inventory', '300', '100'), fact('receivables', '120', '100')],
            'indicators': [{'id': 'gross_margin', 'current': '30.00', 'previous': '35.00', 'change_pp': '-5.00', 'fact_ids': ['cost', 'revenue']},
                           {'id': 'expense_ratio', 'current': '12.00', 'previous': '10.00', 'change_pp': '2.00', 'fact_ids': ['revenue']},
                           {'id': 'attributable_margin', 'current': '52.50', 'previous': '100.00', 'change_pp': '-47.50', 'fact_ids': ['profit', 'revenue']}],
            'cards': [{'id': 'growth', 'title': '增长质量', 'status': 'attention', 'conclusion': '收入增速显著快于利润'}]},
        'bridge': {'status': 'balanced', 'page': 146, 'evidence_id': 'p146',
                   'rows': [{'id': 'inventory', 'current': '-200'}, {'id': 'receivables', 'current': '-20'}]},
    }


class ClaimTest(unittest.TestCase):
    def test_user_example_splits_facts_from_market_leap(self):
        c = check_claim(report(), '收入增加，但是净利润却没有明显增长，说明企业增速变缓，可能接近周期末期，股价即将下跌')
        verdicts = {tuple(a['labels']): a['verdict'] for a in c['atoms']}
        self.assertEqual(verdicts[('营业收入',)], 'consistent')
        self.assertEqual(verdicts[('归母净利润',)], 'consistent', '+5% counts as no obvious growth under the stated rule')
        leaps = {l['id'] for l in c['leaps']}
        self.assertIn('market', leaps)
        self.assertIn('slowdown', leaps)
        self.assertEqual(c['signals'][0]['id'], 'growth')
        self.assertTrue(c['explanations'], 'profit discussion gets a margin decomposition')

    def test_contradiction_is_reported_not_hidden(self):
        c = check_claim(report(profit=('300', '100')), '净利润没有明显增长')
        self.assertEqual(c['atoms'][0]['verdict'], 'contradicted')
        self.assertIn('+200.00%', c['atoms'][0]['detail'])

    def test_numbers_and_thresholds(self):
        r = report()
        self.assertEqual(check_claim(r, '营收增长超过50%')['atoms'][0]['verdict'], 'consistent')
        self.assertEqual(check_claim(r, '营收增长不到50%')['atoms'][0]['verdict'], 'contradicted')
        self.assertEqual(check_claim(r, '营收翻倍')['atoms'][0]['verdict'], 'consistent')
        self.assertEqual(check_claim(r, '毛利率下降')['atoms'][0]['verdict'], 'consistent')
        self.assertEqual(check_claim(r, '毛利率上升')['atoms'][0]['verdict'], 'contradicted')

    def test_cash_not_keeping_up_compares_with_previous_clause(self):
        c = check_claim(report(), '营收大增但现金流没跟上')
        atom = c['atoms'][1]
        self.assertEqual(atom['labels'], ['经营现金流净额', '营业收入'])
        self.assertEqual(atom['verdict'], 'consistent')

    def test_fraud_leap_gets_counter_evidence_but_no_verdict(self):
        c = check_claim(report(), '现金流比利润少很多，说明财务造假')
        leap = next(l for l in c['leaps'] if l['id'] == 'fraud')
        self.assertTrue(any('勾稽平衡' in e['text'] for e in leap['counter']))
        self.assertTrue(leap['needs'])
        self.assertNotIn('确认造假', str(c))

    def test_inventory_leap_uses_growth_comparison(self):
        leap = check_claim(report(), '存货暴增，说明产品卖不出去')['leaps'][0]
        self.assertEqual(leap['id'], 'demand')
        self.assertIn('跑赢', leap['support'][0]['text'])

    def test_slowdown_uses_prior_report_when_available(self):
        prior = {'diagnosis': {'facts': [fact('revenue', '100', '25'), fact('profit', '100', '50')]}}
        leap = next(l for l in check_claim(report(), '营收增速放缓', prior)['leaps'] if l['id'] == 'slowdown')
        self.assertIn('放缓', leap['support'][0]['text'])

    def test_missing_data_is_unverifiable_and_unknown_text_is_explained(self):
        r = report()
        r['diagnosis']['facts'] = [f for f in r['diagnosis']['facts'] if f['id'] != 'cashflow']
        self.assertEqual(check_claim(r, '现金流下降')['atoms'][0]['verdict'], 'unverifiable')
        empty = check_claim(r, '今天天气不错')
        self.assertEqual(empty['atoms'], [])
        self.assertIn('没有识别到', empty['headline'])


if __name__ == '__main__':
    unittest.main()
