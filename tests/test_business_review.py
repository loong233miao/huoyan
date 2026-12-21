import unittest

from app.business_review import model_for, review
from app.market_screen import analyze, compare
from test_market_screen import fact


class BusinessReviewTests(unittest.TestCase):
    def sample(self, industry='半导体'):
        current = fact(130, 20, 7, -5, industry) | {'receivables': 45, 'inventory': 30}
        row = analyze({0: fact(100), 3: fact(400, 40, 35, 3), 4: current}, 4)
        compare([row])
        history = [dict(period=str(number), quarter=fact(130 if number < 4 else 100, cash=10 if number == 0 else 0),
                        cumulative=current, receivables=45 if number == 0 else 15, inventory=30 if number == 0 else 20)
                   for number in range(8)]
        return row, history

    def test_conflicting_signals_and_multiple_independent_tests(self):
        row, history = self.sample()
        result = review(row, history)
        self.assertIn('没有带动扣非', result['conclusion'])
        self.assertEqual(len(result['risks']), 4)
        self.assertIn('25.50 元', result['risks'][1]['detail'])
        self.assertTrue(result['pro'] and result['con'])
        self.assertEqual({view['name'] for view in result['perspectives']}, {'彼得·林奇', '段永平', '查理·芒格'})
        history[2] = {'missing': True}
        self.assertEqual([view['name'] for view in review(row, history)['perspectives']], ['段永平'])

    def test_exclusions_and_unknown_sector(self):
        self.assertEqual(model_for(None)['label'], '分部核查')
        for industry in ('银行Ⅱ', '保险Ⅱ', '证券Ⅱ', '多元金融'):
            result = review(*self.sample(industry))
            self.assertNotIn('存货', str(result))
            self.assertNotIn('经营现金', str(result))
            self.assertNotIn('查理·芒格', str(result))
        self.assertIn('良率', model_for('半导体')['check'])
        self.assertIn('产线', model_for('工程机械')['driver'])
        self.assertIn('价差', model_for('农化制品')['driver'])
        self.assertIn('渠道', model_for('白酒Ⅱ')['check'])

    def test_no_invented_baseline(self):
        row = analyze({0: fact(80)}, 0)
        compare([row])
        result = review(row, [dict(quarter=row['quarter'])])
        self.assertIn('缺少', result['conclusion'])
        self.assertFalse(result['pro'] or result['con'] or result['risks'] or result['perspectives'])
