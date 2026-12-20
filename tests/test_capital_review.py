import unittest

from app.cycle_reading import cycle_reading
from app.diagnosis import statement_facts
from test_cycle_reading import annual
from test_operating_lenses import add, cards


NOTES = '''（1）固定资产情况
单位：元
项目 机器 房屋 合计
一、账面原值：
1.期初余额 80,000.00 20,000.00 100,000.00
2.本期增加金额 40,000.00 10,000.00 50,000.00
（2）在建工程转入 20,000.00 10,000.00 30,000.00
3.本期减少金额 5,000.00 5,000.00
4.期末余额 115,000.00 30,000.00 145,000.00
二、累计折旧
1.期初余额 15,000.00 5,000.00 20,000.00
2.本期增加金额 6,000.00 1,000.00 7,000.00
（1）计提 6,000.00 1,000.00 7,000.00
3.本期减少金额 2,000.00 2,000.00
4.期末余额 19,000.00 6,000.00 25,000.00
三、减值准备
四、账面价值
1.期末账面价值 96,000.00 24,000.00 120,000.00
2.期初账面价值 65,000.00 15,000.00 80,000.00'''


def plant(text=NOTES, code='888888'):
    report = add(annual(code=code), fixed_assets=(12, 8), assets=(60, 55), construction=(6, 9))
    first, second = text.split('二、累计折旧')
    report['evidence'].extend([dict(id='first', page=4, text=first), dict(id='second', page=5, text='二、累计折旧' + second)])
    return report


class CapitalReviewTest(unittest.TestCase):
    def test_consolidated_balance_excludes_parent_and_foreign_currency(self):
        text = ('合并资产负债表\n2025年12月31日\n单位：万元\n项目 期末余额 期初余额\n固定资产 15.00 10.00\n'
                '在建工程 6.00 8.00\n资产总计 80.00 70.00\n母公司资产负债表\n固定资产 99.00 98.00')
        report = annual()
        report['evidence'][0]['text'] = text
        facts = statement_facts(report)
        self.assertEqual(facts['fixed_assets']['current'], '15.00')
        self.assertEqual(facts['construction']['previous'], '8.00')
        report['evidence'][0]['text'] = text.replace('万元', '美元')
        self.assertIsNone(statement_facts(report)['fixed_assets']['current'])

    def test_verified_transfer_not_inferred_from_net_change(self):
        for code in ('888888', '123456', '000001'):
            result = cards(plant(code=code))
            self.assertIn('150.00 万元', result['asset_test']['detail'])
            pressure = result['depreciation_test']
            self.assertIn('转入 3.00 万元', pressure['detail'])
            self.assertIn('计提折旧 7000.00 元', pressure['detail'])
            self.assertEqual({source['page'] for source in pressure['sources']}, {1, 4, 5})
            self.assertEqual(pressure['scenario']['base'], '60000')

    def test_broken_rollforward_missing_pages_or_ocr_do_not_authorize_transfer(self):
        for before, after in [('30,000.00', '29,000.00'), ('120,000.00', '121,000.00'),
                              ('50,000.00', '51,000.00'), ('单位：元', '单位：美元')]:
            card = cards(plant(NOTES.replace(before, after)))['depreciation_test']
            self.assertNotIn('在建工程转入', card['detail'])
        for edit in (dict(method='ocr'), dict(page=6)):
            report = plant()
            report['evidence'][-1].update(edit)
            self.assertNotIn('在建工程转入', cards(report)['depreciation_test']['detail'])
        self.assertNotIn('asset_test', cards(add(plant(), assets=(13, 20))))

    def test_follow_up_needs_same_company_contiguous_year_and_reconciled_balance(self):
        report = plant()
        prior = add(annual(2024, revenue=('100', '80'), code='888888'), construction=(9, 4))
        card = cards(report, [prior])['capital_review']
        self.assertIn('尚未同步改善', card['title'])
        self.assertEqual({ref['report_id'] for ref in card['sources']}, {'r2024', 'r2025'})
        for previous in ([prior, prior], [add(annual(2024), construction=(9, 4))], [add(prior, construction=(8, 4))]):
            self.assertNotIn('capital_review', cards(report, previous))

    def test_financial_and_research_paths_do_not_require_fixed_assets(self):
        for industry, term in [('商业银行', '净息差'), ('人寿保险', '承保利润率')]:
            report = plant()
            report['company_brief'] = {'industry': dict(value=industry, page=1, evidence_id='table')}
            result = cards(report)
            self.assertIn(term, result['finance']['limit'])
            self.assertIn('每百元收入', result['finance']['detail'])
            self.assertFalse({'asset_test','depreciation_test'} & result.keys())
        report = add(annual(), research=(30, 12), intangibles=(11, 10))
        self.assertIn('25.00%', cards(report)['research_test']['detail'])
        report['diagnosis']['facts'][1]['previous'] = '85'
        self.assertNotIn('research_test', cards(report))
        self.assertIsNone(cycle_reading(report | {'synthetic': True}))
