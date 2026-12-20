import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from fastapi.testclient import TestClient

from app.main import create_app
from app.market import MarketUnavailable
from app.operations import (comparable_scope, contract_total, matches_period, operations_review, review_documents,
                            snippets, stage, table_rows, verified_cover, volume_comparison)


FILING = dict(code='600001', issuer='issuer', disclosed_code='600001', document_id='100', kind='q3', year=2026,
              date='2026-10-25', title='2026年第三季度报告', url='https://static.cninfo.com.cn/finalpage/2026-10-25/100.pdf')
COVER = '证券代码：600001\n2026 年前三季度主要经营数据公告\n'
VOLUME = '主要产品 产量（万吨） 销量（万吨） 营业收入（万元）\n产品甲 12 9 10,800\n'
PRICES = '''二、主要产品和原材料的价格变动情况
单位：元/吨
主要产品 本期价格 上年同期价格
产品甲 1,200 1,000
主要原材料（不含税采购均价）
单位：元/吨 元/立方米
主要原材料 本期价格 上年同期价格
原料乙 800 600
'''
OLD = '主要产品 产量（万吨） 销量（万吨） 营业收入（万元）\n产品甲 10 10 10,000\n'


def notice(document='123', title='2026年前三季度主要经营数据公告', day='2026-10-25'):
    return dict(secCode='600001', orgId='issuer', adjunctUrl=f'finalpage/{day}/{document}.pdf', announcementTitle=title)


class OperationsTest(unittest.TestCase):
    def test_select_issuer_period_and_bounded_topics(self):
        market = Mock()
        rows = [notice(), notice('12', '产能扩建项目'), notice('13', '中标公告'), notice('14', '募集资金项目延期'),
                notice('21', '扩产', '2026-10-26'), notice('22', '在手订单', '2026-01-01'),
                dict(notice('30'), orgId='another'), dict(notice('31'), secCode='600002'),
                notice('32', '2026年半年度经营数据公告'), notice('33', '投产公告'), notice('34', '产能进展')]
        market.query.return_value = rows, False
        chosen, status, count = review_documents(market, FILING)
        self.assertEqual((status, count), ('partial', 6))
        self.assertEqual([item['id'] for item in chosen], ['123', '34', '13', '33'])
        self.assertEqual(market.query.call_args.kwargs['max_pages'], 4)

    def test_cover_must_identify_the_issuer_and_period(self):
        self.assertTrue(verified_cover([COVER], '600001'))
        self.assertFalse(verified_cover([COVER + '公司代码：600002'], '600001'))
        self.assertFalse(verified_cover(['金额：600001'], '600001'))
        north = dict(FILING, board='bj', name='示例', kind='h1')
        cover = '示例\r\n920001\r\n2026\r\n半年度报告'
        self.assertTrue(verified_cover([cover], '920001', north))
        self.assertFalse(verified_cover([cover], '920001', dict(north, name='另一家')))
        self.assertTrue(matches_period(cover, north))
        self.assertTrue(matches_period('2025 年年度报告', dict(FILING, kind='annual', year=2025)))
        self.assertFalse(matches_period('2025 年第四季度经营数据', dict(FILING, kind='annual', year=2025)))
        for label in ('2026年第三季度', '2026年1-9月及2026年7-9月', '2025年前三季度'):
            self.assertFalse(comparable_scope(label, 2026, 'q3'))

    def test_sales_cost_and_rounded_bridge_are_distinct(self):
        tables = table_rows([COVER + VOLUME, PRICES], 2026, 'q3')
        self.assertEqual(tables['sale'][0]['unit'], '元/吨')
        self.assertEqual(tables['purchase'][0]['unit'], '单位见原表')
        volume_comparison(tables, table_rows([OLD.replace('10,000', '10,001')], 2025, 'q3'))
        item = tables['volume'][0]
        self.assertAlmostEqual(item['sales_change'], -10)
        self.assertEqual(item['sold_rate'], 75)
        self.assertEqual(item['bridge'], dict(volume=-10000000, price=18000000, residual=-10000, change=7990000, price_page=2))

    def test_no_bridge_for_mismatched_unit_duplicate_or_nonreconciled_income(self):
        for old in [OLD.replace('万吨', '吨'), OLD.replace('10,000', '9,000'), OLD + OLD,
                    OLD.replace('10,000', '0'), OLD.replace('10,000', ''), OLD.replace('万元', '亿元')]:
            current = table_rows([VOLUME + PRICES], 2026, 'q3')
            volume_comparison(current, table_rows([old], 2025, 'q3'))
            self.assertNotIn('bridge', current['volume'][0])
        self.assertEqual(table_rows([PRICES + PRICES], 2026, 'q3')['sale'], [])
        for unit in ('美元', '万元', '港元'):
            current = table_rows([VOLUME + PRICES.replace('元/吨', unit + '/吨')], 2026, 'q3')
            volume_comparison(current, table_rows([OLD], 2025, 'q3'))
            self.assertNotIn('bridge', current['volume'][0])

    def test_explicit_headers_must_match_both_years_and_growth(self):
        prices = '主要产品\n2026年1至9月平均售价（元/吨）\n2025年1至9月平均售价（元/吨）\n变动比率（%）\n产品甲 12 10 20.00%'
        self.assertAlmostEqual(table_rows([prices], 2026, 'q3')['sale'][0]['change'], 20)
        for invalid in [prices.replace('20.00%', '0%'), prices.replace('2025', '2024'), prices.replace('1至9', '7至9'),
                        prices.replace('变动比率', '环比'), prices.replace(' 12 ', ' ' + '1' * 400 + ' ')]:
            self.assertEqual(table_rows([invalid], 2026, 'q3')['sale'], [])
        self.assertEqual(table_rows(['2025年1至9月' + VOLUME], 2026, 'q3')['volume'], [])

    def test_contract_heading_and_stage_are_not_revenue(self):
        text = '项 目 数额 比上年同期增长\n新签合同总额（亿元 RMB） 1,250 -0.1%'
        self.assertEqual(contract_total(['', text]), dict(amount=125000000000, growth=-.1, page=2))
        for invalid in [text.replace('同比', '环比').replace('比上年同期', '环比'), text.replace('亿元', '美元'), text + '\n' + text]:
            self.assertIsNone(contract_total([invalid]))
        self.assertIn('未确认', stage('order', '中标候选人尚未签订合同'))
        self.assertIn('未确认', stage('project', '参股公司拟投资建设项目'))
        self.assertIn('中止', stage('project', '已投产项目延期'))
        self.assertIn('非达产', stage('project', '已建成投产'))
        self.assertIn('非收入', stage('order', '本期新签合同额增加'))
        self.assertIn('待核合同', snippets(['客户订单需求强劲，产能利用率充足'])[0]['stage'])

    @patch('app.operations.filing_context')
    @patch('app.operations.public_pages')
    def test_anchor_and_prior_required_for_cross_period_bridge(self, pages, documents):
        documents.return_value = {10: FILING, 6: dict(FILING, date='2025-10-25', year=2025)}
        market = Mock()
        for complete in (True, False):
            market.query.side_effect = [([notice()], complete), ([notice('44', '2025年前三季度经营数据', '2025-10-24')], True)]
            results = [([COVER + VOLUME + PRICES], 1)]
            if complete:
                results.append(([COVER.replace('2026', '2025') + OLD], 1))
            pages.side_effect = results + [(['证券代码：600001\n2025年第三季度报告'], 1)]
            data = operations_review(None, market, '600001', '2026Q3')
            self.assertEqual(data['document'], '100')
            self.assertEqual('bridge' in data['sources'][0]['tables']['volume'][0], complete)
            self.assertEqual(data['sources'][1]['status'], 'unverified')

    @patch('app.operations.filing_context', return_value={10: FILING})
    @patch('app.operations.public_pages')
    def test_partial_sources_do_not_invent_zero(self, pages, documents):
        market = Mock()
        market.query.side_effect = MarketUnavailable('no network')
        pages.return_value = (['证券代码：600001\n2026年第三季度报告。当前公司主要项目已投产。'], 60)
        data = operations_review(None, market, '600001', '2026Q3')
        self.assertEqual(data['coverage'], 'unavailable')
        self.assertEqual(data['sources'][0]['excerpts'][0]['page'], 1)
        market.query.side_effect = None
        market.query.return_value = [notice()], True
        pages.side_effect = [MarketUnavailable('bad pdf'), (['证券代码：600002'], 1)]
        sources = operations_review(None, market, '600001', '2026Q3')['sources']
        self.assertEqual([source['status'] for source in sources], ['unreadable', 'unverified'])
        self.assertTrue(all(not source['tables'] and not source['excerpts'] for source in sources))

    def test_only_local_explicit_queries(self):
        with tempfile.TemporaryDirectory() as temp, patch('app.main.operations_review') as lookup:
            root = Path(temp)
            route = '/api/market/operations/600001?period=2026Q3'
            with TestClient(create_app(root / 'reports.db', catalog_path=root / 'catalog.db', guest_workspaces=True)) as guest:
                self.assertEqual(guest.post(route).status_code, 403)
            with TestClient(create_app(root / 'reports.db', catalog_path=root / 'catalog.db')) as client:
                self.assertEqual(client.post(route.replace('Q3', 'Q5')).status_code, 422)
                lookup.assert_not_called()
                lookup.return_value = dict(document='100')
                self.assertEqual(client.post(route).json()['document'], '100')
                self.assertEqual(lookup.call_args.args[-2:], ('600001', '2026Q3'))
