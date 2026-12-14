import unittest

from app.profile import profile
from app.compare import compare


COVER = '证券代码：300308 证券简称：中际旭创 公告编号：2026-020\n中际旭创股份有限公司\n2025 年度报告'
TOC = '目录\n第一节 重要提示、目录和释义 2\n第二节 公司简介和主要财务指标 7\n第三节 管理层讨论与分析 11\n第八节 财务报告 86'
CH2 = '第二节 公司简介和主要财务指标\n一、公司信息\n股票简称 中际旭创 股票代码 300308'
CH3 = ('第三节 管理层讨论与分析\n一、报告期内公司所处行业情况\n'
       '前五名客户合计销售金额占年度销售总额比例 75.98%\n'
       '前五名供应商合计采购金额占年度采购总额比例 51.50%\n'
       '研发投入占营业收入比例 4.38% 5.10% -0.72%\n'
       '报告期末在职员工的数量合计（人） 11,625')
CH8 = '第八节 财务报告\n一、审计报告\n审计意见类型 标准的无保留意见\n审计报告签署日期 2026 年 03 月'


def report(texts=(COVER, TOC, CH2, CH3, CH8), name='中际旭创_300308_2025年年度报告'):
    return {'name': name, 'source_type': 'pdf', 'evidence': [
        {'id': f'p{i}', 'page': i, 'section': '原文', 'text': t} for i, t in enumerate(texts, 1)]}


class ProfileTest(unittest.TestCase):
    def test_company_brief_uses_disclosed_prose_not_toc_or_ocr(self):
        texts = (COVER, TOC, '三、管理层讨论与分析\n公司的主营业务为光通信模块的研发与销售。近年来，公司拓展海外市场。\n'
                 '公司所属的行业为光通信行业，受算力需求影响。\n二、核心竞争力分析\n公司披露核心优势包括自主研发及交付能力。')
        r = report(texts)
        r['evidence'].append({'id': 'p4', 'page': 4, 'method': 'ocr', 'text': '公司所属的行业为金融行业。'})
        result = profile(r)['company_brief']
        self.assertEqual(result['industry']['value'], '光通信行业')
        self.assertEqual(result['business']['value'], '光通信模块的研发与销售')
        self.assertIn('自主研发及交付能力', result['competition']['value'])
        self.assertEqual(result['competition']['evidence_id'], 'p3')

    def test_shanghai_table_headers_are_not_names(self):
        text = '股票种类 股票上市交易所 股票简称 股票代码 变更前股票简称\nA股 上海证券交易所 阳光照明 600261 浙江阳光'
        p = profile(report((text,), name='2025年度报告'))
        self.assertEqual((p['short_name']['value'], p['code']['value']), ('阳光照明', '600261'))
        self.assertIsNone(profile(report((text.split('\n')[0],)))['short_name'])

    def test_two_share_classes_use_the_a_share_identity(self):
        p = profile(report(('股票简称 冰山冷热；冰山 B 股票代码 000530；200530\n公司的中文简称 冰山冷热',)))
        self.assertEqual((p['short_name']['value'], p['code']['value']), ('冰山冷热', '000530'))

    def test_named_audit_report_in_important_notice_has_page(self):
        text = '重要提示\n会计师事务所对公司2025年度财务报表出具了包含与持续经营相关的重大不确定性段落的无保留意见审计报告。'
        p = profile(report((COVER, text)))
        self.assertEqual(p['audit']['value'], '带持续经营重大不确定性段落的无保留意见')
        self.assertEqual(p['audit']['page'], 2)
        self.assertIsNone(profile(report((COVER, text.replace('出具了', '预计将出具'))))['audit'])

    def test_identity_audit_and_disclosures_have_sources(self):
        p = profile(report())
        self.assertEqual(p['code']['value'], '300308')
        self.assertEqual(p['short_name']['value'], '中际旭创')
        self.assertEqual(p['year']['value'], '2025')
        self.assertEqual(p['audit']['value'], '标准的无保留意见')
        self.assertEqual(p['audit']['page'], 5)
        values = {d['id']: d for d in p['disclosures']}
        self.assertEqual(values['top5_customers']['value'], '75.98')
        self.assertEqual(values['top5_suppliers']['value'], '51.50')
        self.assertEqual(values['rd_ratio']['value'], '4.38')
        self.assertEqual(values['employees']['value'], '11625')
        for item in p['disclosures']:
            self.assertTrue(item['evidence_id'])
            self.assertTrue(item['quote'])

    def test_chapters_skip_table_of_contents_and_keep_order(self):
        chapters = profile(report())['chapters']
        self.assertEqual([(c['no'], c['title'], c['page']) for c in chapters],
                         [('二', '公司简介和主要财务指标', 3), ('三', '管理层讨论与分析', 4), ('八', '财务报告', 5)])

    def test_missing_items_are_not_invented(self):
        p = profile(report(('无关文字',), name='random'))
        self.assertIsNone(p['code'])
        self.assertIsNone(p['audit'])
        self.assertEqual(p['chapters'], [])
        self.assertEqual(p['disclosures'], [])

    def test_conflicting_values_are_not_chosen(self):
        other = CH3.replace('75.98', '60.00')
        values = {d['id'] for d in profile(report((COVER, CH3, other)))['disclosures']}
        self.assertNotIn('top5_customers', values)
        self.assertIn('top5_suppliers', values)


def analyzed(name, code, year, revenue, previous, margin):
    return {'id': name, 'name': name, 'synthetic': False,
            'profile': {'code': {'value': code}, 'short_name': {'value': name}, 'year': {'value': year},
                        'disclosures': [{'id': 'rd_ratio', 'label': '研发投入占营业收入比例', 'value': '4.00', 'unit': '%',
                                         'page': 3, 'evidence_id': 'p3'}]},
            'diagnosis': {'attention_count': 1, 'facts': [
                {'id': 'revenue', 'label': '营业收入', 'current': revenue, 'previous': previous, 'unit': '元',
                 'page': 7, 'evidence_id': 'p7', 'period': f'{year}年度'},
                {'id': 'profit', 'label': '归母净利润', 'current': None, 'previous': None, 'unit': None,
                 'page': None, 'evidence_id': None, 'period': None}],
                'indicators': [{'id': 'gross_margin', 'label': '毛利率', 'current': margin, 'previous': None}]}}


class CompareTest(unittest.TestCase):
    def test_compare_normalizes_units_computes_growth_and_marks_missing(self):
        result = compare([analyzed('B', '2', '2025', '300000000', '200000000', '30.00'),
                          analyzed('A', '1', '2024', '100000000', None, None)])
        self.assertEqual([r['name'] for r in result['reports']], ['A', 'B'])
        rows = {r['id']: r for r in result['rows']}
        self.assertEqual(rows['revenue']['values'][1]['value'], '3.00')
        self.assertEqual(rows['revenue']['values'][1]['page'], 7)
        self.assertEqual(rows['revenue_growth']['values'][1]['value'], '50.00')
        self.assertIsNone(rows['revenue_growth']['values'][0])
        self.assertIsNone(rows['profit']['values'][0])
        self.assertEqual(rows['gross_margin']['values'][1]['value'], '30.00')
        self.assertEqual(rows['rd_ratio']['values'][0]['value'], '4.00')
        self.assertIn('不', result['notice'])


if __name__ == '__main__':
    unittest.main()
