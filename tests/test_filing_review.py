import unittest

from app.cycle_reading import cycle_reading
from app.investment_context import case_from_reading
from test_cycle_reading import annual
from test_operating_lenses import add, cards


def example(receipts=115, prior=80):
    report = add(annual(), cashflow=(20, 10))
    first = ('合并现金流量表\n单位：万元\n项目 2025年度 2024年度\n一、经营活动产生的现金流量：\n'
             f'销售商品、提供劳务收到的现金 {receipts} {prior}\n收到的税费返还 3 2\n'
             '经营活动现金流入小计 125 100\n购买商品、接受劳务支付的现金 90 70')
    last = ('经营活动现金流出小计 105 90\n经营活动产生的现金流量净额 20 10\n二、投资活动产生的现金流量：\n'
            '购建固定资产、无形资产和其他长期资产支付的现金 8 9')
    report['evidence'] += [dict(id='first', page=3, text=first), dict(id='last', page=4, text=last)]
    return report


def concentration(report, share):
    report['profile']['disclosures'] = [dict(id='top5_customers', unit='%', value=share, evidence_id='customers', page=5)]
    report['evidence'].append(dict(id='customers', page=5, text=f'前五名客户合计销售金额占年度销售总额比例 {share}%'))
    return report


class FilingReviewTests(unittest.TestCase):
    def test_equal_net_flows_do_not_imply_equal_collections(self):
        strong, weak = cards(example()), cards(example(90))
        self.assertIn('增加 35.00 万元', strong['direct_cash']['detail'])
        self.assertIn('减少 5.00 万元', strong['direct_cash']['detail'])
        self.assertIn('1.00 万元', strong['collection_test']['alternative'])
        self.assertIn('决定', strong['collection_test']['finding'])
        self.assertIn('没有增加', weak['collection_test']['finding'])
        self.assertEqual([ref['page'] for ref in strong['direct_cash']['sources']], [1, 3, 4])
        report = example()
        context = case_from_reading(report['id'], cycle_reading(report))
        self.assertTrue(any('销售收现' in row['result'] and 4 in row['pages'] for row in context['checks']))

    def test_bad_unit_year_scope_or_total_never_qualify(self):
        for index, old, new in [(-2, '合并', '母公司'), (-2, '2025年度', '2023年度'), (-2, '万元', '美元'),
                                (-2, '125 100', '125 99'), (-1, '105 90', '105 89'), (-1, '20 10', '21 10'),
                                (-2, '115 80', '126 80'), (-2, '90 70', '90 91'), (-2, '项目', '调整后 项目')]:
            report = example()
            row = report['evidence'][index]
            row['text'] = row['text'].replace(old, new)
            self.assertNotIn('direct_cash', cards(report), (old, new))
        for change in (dict(method='ocr'), dict(page=9)):
            report = example()
            report['evidence'][-1].update(change)
            self.assertNotIn('collection_test', cards(report))
        report = example()
        report['evidence'] += [dict(row, id='other'+row['id'], page=row['page']+2) for row in report['evidence'][-2:]]
        self.assertNotIn('direct_cash', cards(report))

    def test_concentration_requires_disclosure_and_matched_prior(self):
        report = concentration(example(), '75.00')
        prior = concentration(annual(2024, ('100','80')), '65.00')
        row = cards(report, [prior])['customer_exposure']
        self.assertIn('+10.00 个百分点', row['detail'])
        self.assertIn('7.50%', row['detail'])
        self.assertIn('30.00%', row['alternative'])
        prior['profile']['code']['value'] = '000002'
        self.assertNotIn('65.00%', cards(report, [prior])['customer_exposure']['detail'])
        report['profile']['disclosures'][0]['value'] = '99.00'
        self.assertNotIn('customer_exposure', cards(report))
        self.assertIn('其余客户销售占比为零', cards(concentration(example(), '100'))['customer_exposure']['detail'])

    def test_ineligible_data_stays_out(self):
        report = example()
        self.assertEqual(cycle_reading(report)['reverse_basis']['profit'], '140000')
        self.assertNotIn('reverse_basis', cycle_reading(add(report, deducted_profit=(-3, 2))))
        report['company_brief'] = {'industry': dict(value='商业银行', evidence_id='table', page=1)}
        self.assertNotIn('review_ids', cycle_reading(report))
        self.assertIsNone(cycle_reading(report | {'synthetic': True}))
