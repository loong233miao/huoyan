import unittest
from unittest.mock import patch

from app.annual_evidence import annual_evidence, bank_ratios, management_plans, note_leads, reported_sales, settle_plans, verified_year


class AnnualEvidenceTests(unittest.TestCase):
    def test_artwork_cover_needs_interior_listing(self):
        filing = dict(year=2025, disclosed_code='600001', name='示例')
        listing = '股票代码\nA股 上海证券交易所 示例 600001'
        inner = '公司代码：600001 公司简称：示例\n2025 年年度报告'
        art = '年度报告\n2025\nANNUAL REPORT\n股票代码：\nCompany Name\n600001.SH）'
        self.assertTrue(verified_year(['封面图', inner, listing], filing))
        self.assertTrue(verified_year([art, '', '', '', '', '2025年年度报告', listing], filing))
        self.assertFalse(verified_year([art, '2025年年度报告'], filing))
        self.assertFalse(verified_year([art, '2024年年度报告', listing], filing))
        self.assertFalse(verified_year(['证券代码：600002',inner,listing], filing))
        self.assertFalse(verified_year(['封面图',inner,listing.replace('示例','其他')], filing))

    def test_scoped_plan_cannot_be_settled_with_group_sales(self):
        for scope in ('境外', '华东', '零售', '某产品', '海外', '境内', '出口'):
            plan = management_plans([f'公司2025年计划实现{scope}营业收入100亿元。'], 2024)[0]
            self.assertNotIn('target', plan)
        self.assertEqual(management_plans(['公司2025年计划实现营业收入100亿元。'], 2024)[0]['target'], 1e10)
        self.assertIsNone(reported_sales(['分地区 2025年 2024年\n营业收入（元） 150 100'], 2025))
        self.assertEqual(reported_sales(['2025年 2024年\n营业收入（千元） 150 100'], 2025)['value'], 150000)

    def test_strict_code_and_year(self):
        filing = dict(year=2025, disclosed_code='600001', name='示例')
        self.assertTrue(verified_year(['公司代码：600001 2025 年年度报告'], filing))
        self.assertFalse(verified_year(['公司代码：600002 2025 年年度报告'], filing))
        self.assertFalse(verified_year(['公司代码：6000012025年年度报告'], filing))
        self.assertTrue(verified_year(['股票代碼：600001', '2025年度报告'], filing))
        self.assertTrue(verified_year(['', '2025年年度报告', '股票代码\nA股 上海证券交易所 示例 600001'], filing))
        for cover in ['证券代码：600001 2024年度报告', '证券代码：600002 2025年度报告', '2025年半年度报告']:
            self.assertFalse(verified_year([cover], filing))

    def test_no_invented_outcome(self):
        plan = management_plans(['公司2025年计划实现新签合同额超过4万亿元，营业收入超过2.28万亿元。'], 2024)[0]
        self.assertEqual(plan['target'], 2.28e12)
        prior = dict(plans=[plan], date='2025-03-23', year=2024)
        current = dict(sales=dict(page=11, value=2.28e12), year=2025, date='2026-03-25', url='pdf')
        settle_plans(prior, current | dict(year=2026))
        settle_plans(prior | dict(date='2026-01-01'), current)
        self.assertNotIn('met', plan)
        settle_plans(prior, current)
        self.assertFalse(plan['met'])
        self.assertNotIn('target', management_plans(['若需求增长，公司2025年计划实现营业收入100亿元。'], 2024)[0])
        self.assertFalse(management_plans(['2025年行业预计营业收入达到500亿元。'], 2024))

    def test_listing_requires_matching_name_code_and_cover(self):
        filing = dict(year=2025, disclosed_code='000001', name='示例')
        cover = '示例股份有限公司 2025 年年度报告'
        listing = '股票简称 示例 股票代码 000001（A股）、0002（H股）\n公司的中文名称 示例股份有限公司'
        other = listing.replace('000001', '000002')
        self.assertTrue(verified_year([cover, listing], filing))
        for pages in [[cover, other], [cover + ' 证券代码 000002', listing], [cover, listing, other],
                      [cover, listing.replace('示例股份', '其他股份')], [cover, listing.replace('示例 股票', '其他 股票')],
                      [cover] + [''] * 17 + [listing]]:
            self.assertFalse(verified_year(pages, filing))

    def test_capital_ratios_keep_methods_separate(self):
        page = '2025年 2024年 %\n高级法\n核心一级资本充足率 10 11\n权重法\n核心一级资本充足率 12 13'
        self.assertEqual([item['label'] for item in bank_ratios([page], 2025)],
                         ['核心一级资本充足率（高级法）', '核心一级资本充足率（权重法）'])

    def test_header_units_duplicates_and_bank_scope(self):
        page = '单位：千元 2025年 2024年\n营业收入 1,200 900 12.5%'
        self.assertEqual(reported_sales([page], 2025)['value'], 1200000)
        self.assertIsNone(reported_sales([page, page.replace('1,200', '2,400')], 2025))
        self.assertIsNone(reported_sales([page.replace('千元', '美元')], 2025))
        ratios = '财务比率(%) 2025年 2024年\n净利息收益率(2) 1.87 1.98 下降0.11个百分点'
        self.assertEqual(bank_ratios([ratios], 2025)[0]['delta'], -.11)
        self.assertFalse(bank_ratios([ratios], 2024))
        self.assertFalse(bank_ratios([ratios, ratios.replace('1.87', '1.89')], 2025))

    def test_deep_page_and_future_cutoff(self):
        document = dict(year=2025, kind='annual', date='2026-03-25', document_id='1', url='pdf', disclosed_code='600001', industry='机械')
        pages = ['股票代码：600001 2025年度报告'] + [''] * 80 + ['附注：存货跌价准备期末余额 12,300 万元，相关资产组存在减值风险，需要进一步核对。']
        self.assertEqual(note_leads(pages)[0]['page'], 82)
        with patch('app.annual_evidence.filing_context',return_value={1:document | dict(year=2024,date='2026-05-01'),5:document}), \
                patch('app.annual_evidence.public_pages',return_value=(pages, 82)) as fetch:
            result = annual_evidence(None, '600001', '2025Q4')
            self.assertEqual(len(result['reports']), 1)
            fetch.assert_called_once()
