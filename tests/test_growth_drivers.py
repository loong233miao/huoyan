import unittest

from app.cycle_reading import cycle_reading
from app.investment_context import case_from_reading
from test_cycle_reading import annual


REGIONS = '''营业收入构成
单位：万元
2025 年 2024 年 同比增减
金额 占营业收入比重 金额 占营业收入比重
营业收入合计 120.00 100% 100.00 100% 20.00%
分地区
境内 30.00 25% 40.00 40% -25.00%
境外 90.00 75% 60.00 60% 50.00%
分销售模式'''

SECTOR = '''单位：万元
营业收入 营业成本 毛利率 营业收入比上年同期增减 营业成本比上年同期增减 毛利率比上年同期增减
分行业
通信行业 120.00 84.00 30.00% 20.00% 5.00% 10.00%
分产品'''


def report_with(text, **kwargs):
    report = annual(**kwargs)
    report['evidence'].append(dict(id='mix', page=3, text=text))
    return report


def cards(report, *args, **kwargs):
    result = cycle_reading(report, *args, **kwargs) or {}
    return {card['id']: card for card in result.get('questions', []) if card['id'] in result.get('driver_ids', [])}


class GrowthDriversTest(unittest.TestCase):
    def test_geography_reconciles_amounts_both_years_and_reverses_growth(self):
        report = report_with(REGIONS)
        card = cards(report)['region_test']
        self.assertIn('境外增长抵消了境内下滑', card['title'])
        self.assertIn('变化 30.00 万元', card['detail'])
        self.assertIn('同比 -10.00%', card['detail'])
        self.assertIn('下降 22.22%', card['detail'])
        self.assertEqual({source['page'] for source in card['sources']}, {1, 3})
        reading = cycle_reading(report)
        self.assertIn('境外', str(case_from_reading(report['id'], reading)))
        self.assertNotIn('林奇', str(case_from_reading(report['id'], reading)))
        self.assertEqual(next(view['driver'] for view in reading['perspectives'] if '林奇' in view['name']), 'region_test')

    def test_geography_rejects_bad_scope_duplicate_ocr_and_bad_units(self):
        for original, replacement in [('2024 年', '2023 年'), ('境外', '境内'), ('境内', '零件'), ('万元', '美元'),
                                      ('60.00', '60.01'), ('30.00', '30.01'), ('25%', '70%'), ('50.00%', '40%'),
                                      ('分销售模式', '其他'), ('100.00 100%', '100.01 100%')]:
            with self.subTest(replacement=replacement):
                self.assertNotIn('region_test', cards(report_with(REGIONS.replace(original, replacement))))
        report = report_with(REGIONS)
        report['evidence'][-1]['method'] = 'ocr'
        self.assertNotIn('region_test', cards(report))
        report['evidence'][-1].pop('method')
        report['evidence'].append(dict(id='copy', page=4, text=REGIONS))
        self.assertNotIn('region_test', cards(report))
        self.assertEqual(cards(report | {'synthetic': True}), {})

    def test_physical_counts_can_reconcile_even_when_disclosed_growth_does_not(self):
        report = report_with(REGIONS, stock=('18', '10', '88'))
        result = cycle_reading(report)
        self.assertNotIn('volume', [item['id'] for item in result['questions']])
        card = cards(report)['physical_test']
        self.assertTrue(card['conflict'])
        self.assertIn('披露 +88.00%', card['detail'])
        self.assertIn('复算 +80.00%', card['detail'])
        self.assertNotIn('physical_test', cards(report_with(REGIONS, sales=('120', '100', '9'))))
        self.assertNotIn('physical_test', cards(report_with(REGIONS, stock=('19', '10', '88'))))
        self.assertIn('未解释', cards(annual(stock=('19', '10', '90')))['physical_test']['detail'])

    def test_three_year_inventory_requires_all_overlapping_physical_figures(self):
        report = annual(stock=('8', '10', '-20'))
        earlier = annual(2024, revenue=('100', '80'), sales=('100', '80', '25'), stock=('10', '4', '150'))
        page = earlier['evidence'][1]
        page['text'] = page['text'].replace('128 100 28%', '100 100 0%')
        card = cards(report, [earlier])['physical_test']
        self.assertIn('5.00%、10.00%、6.67%', card['detail'])
        self.assertIn('还没回到', card['detail'])
        self.assertEqual({source['report_id'] for source in card['sources']}, {'r2025', 'r2024'})
        page['text'] = page['text'].replace('100 100 0%', '103 100 3%')
        self.assertNotIn('近三年', cards(report, [earlier])['physical_test']['detail'])

    def test_industry_assumption_never_becomes_a_product_or_price_fact(self):
        report = report_with(SECTOR, product='通信设备行业')
        report['evidence'][1]['text'] = report['evidence'][1]['text'].replace('件 ', '万只 ')
        card = cards(report)['unit_test']
        self.assertTrue(card['proxy'])
        self.assertIn('不是产品实售价', card['detail'])
        self.assertIn('1.00 → 1.00 元/只', card['detail'])
        self.assertIn('销量贡献 4.00 万元', card['detail'])
        self.assertIn('单位成本贡献 12.00 万元', card['detail'])
        self.assertIn('20.00% 至约 144.00 万只', card['detail'])
        self.assertIn('比本期产量多 16.00 万只', card['detail'])
        self.assertNotIn('unit_margin', [item['id'] for item in cycle_reading(report)['questions']])
        self.assertEqual(card['scenario']['made'], '128')

    def test_no_proxy_on_unrelated_or_unreconciled_industries(self):
        for text in (SECTOR.replace('通信行业', '纺织行业'), SECTOR.replace('5.00%', '6.00%'),
                     SECTOR.replace('84.00', '84.01'), SECTOR.replace('分行业', '分产品')):
            self.assertNotIn('unit_test', cards(report_with(text, product='通信设备行业')))
        report = report_with(SECTOR, product='通信设备行业')
        report['diagnosis']['facts'][1]['previous'] = '99'
        self.assertNotIn('unit_test', cards(report))

    def test_exact_product_uses_its_own_revenue_and_handles_zero_margin_after_cut(self):
        product = dict(name='零件', revenue='1000000', cost='950000', growth='0', cost_growth='0',
                       margin='5', delta='0', report_id='r2025', evidence_id='table', page=1)
        card = cards(annual(cost=('100','100')), products=[product])['unit_test']
        self.assertFalse(card['proxy'])
        self.assertEqual(card['scenario']['sales'], '1000000')
        self.assertIn('多卖也保不住', card['detail'])
        self.assertNotIn('unit_test', cards(annual(), products=[product | {'name':'不同产品'}]))
