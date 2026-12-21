import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from fastapi.testclient import TestClient

from app import industry_chain as chain
from app.catalog import Catalog
from app.main import create_app
from test_catalog import annual as announcement
from test_cycle_reading import annual
from test_periodic import H1, extract, report as interim_report


class LocalComparisonTests(unittest.TestCase):
    def test_no_sector_or_named_issuer_required(self):
        current = annual(code='123456') | {'id': 'current'}
        other = annual(code='654321', revenue=('110','100')) | {'id': 'other'}
        result = chain.local_comparison(current, [other])
        self.assertIn('高 10.00 个百分点', result['lead'])
        self.assertIn('相差 10.00 万元', result['detail'])
        self.assertIn('不自动视为同业', result['notice'])
        self.assertEqual(result['rows'][0]['profit_rate'], 12.5)
        for row in result['rows']:
            self.assertEqual({source['report_id'] for source in row['sources']}, {row['report_id']})
        other['company_brief'] = {'industry': dict(value='商业银行', evidence_id='table', page=1)}
        self.assertNotIn('cash_rate', chain.local_comparison(current, [other])['rows'][1])

    def test_invalid_or_ambiguous_selection(self):
        current = annual(code='123456') | {'id': 'current'}
        other = annual(code='654321') | {'id': 'other'}
        for selection in ([], [current], [other, other], [annual(year=2024)], [other | {'synthetic':True}],
                          [other | {'disclosure':{'code':'111111'}}], [other | {'evidence':[]}]):
            self.assertIsNone(chain.local_comparison(current, selection))
        other['diagnosis']['facts'][0]['disclosed_not_applicable'] = True
        self.assertIsNone(chain.local_comparison(current, [other]))

    def test_interim_comparison_uses_matching_cumulative_period(self):
        reports = [interim_report('半年度报告', H1, rid=code, code=code) for code in ('002233','600987')]
        for doc in reports:
            doc['interim'] = extract(doc)
        current, other = reports
        result = chain.local_comparison(current, [other])
        self.assertIn('半年累计', result['scope'])
        self.assertEqual(result['rows'][1]['growth'], 16.67)
        self.assertNotIn('quote', result['rows'][1]['sources'][0])
        other['interim']['risky'] = True
        self.assertIsNone(chain.local_comparison(current, [other]))
        other['interim'].update(risky=False, quarter=3)
        self.assertIsNone(chain.local_comparison(current, [other]))

    def test_endpoint_rejects_missing_reports_bad_ids_and_duplicate_selection(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            with TestClient(create_app(root / 'reports.db', catalog_path=root / 'catalog.db')) as client:
                path = '/api/reports/current/sample-comparison'
                for ids in ([], ['bad'], ['b'*32]*2, [str(index)*32 for index in range(5)]):
                    self.assertEqual(client.post(path, json={'ids':ids}).status_code, 422)
                self.assertEqual(client.post(path, json={'ids':['a'*32]}).status_code, 404)
                with patch('app.main.Store.get', side_effect=[annual(code='111111'), annual(code='222222') | {'id':'a'*32}]):
                    self.assertEqual(client.post(path, json={'ids':['a'*32]}).status_code, 200)


def filing(code='300502', revenue=('120', '100'), cost=('84', '80'), product='光模块'):
    report = annual(code=code, revenue=revenue, cost=cost)
    report['evidence'].append(dict(id='business', page=3, text=f'公司主要业务是生产和销售{product}。'))
    return report


def listing(code, document):
    return announcement(document, code=code, name='样本' + code) | {'orgId': 'issuer' + code}


class IndustryChainTests(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.catalog = Catalog(self.root / 'catalog.db')
        self.catalog.save(None, [listing('300308', 1), listing('002281', 2), listing('688498', 3)], {})
        self.report = filing()

    @staticmethod
    def load(row, pattern):
        report = filing(row['code'], ('110', '100'), ('77', '80')) if row['code'] == '300308' else (
            filing(row['code'], ('250', '100'), product='激光器芯片') if row['code'] == '688498'
            else filing(row['code'], ('105', '100'), ('84', '80')))
        return chain.public_snapshot(report, row, pattern)

    def test_external_evidence_changes_three_tests_not_the_report(self):
        facts = self.report['diagnosis']['facts']
        facts.append(dict(facts[0], id='inventory', current='23', previous='20'))
        initial = chain.build(self.report, self.catalog)
        self.assertEqual((initial['ready'], initial['tests']), (0, {}))
        self.assertIn('如果', initial['lead'])
        result = chain.build(self.report, self.catalog, self.load)
        self.assertEqual(result['ready'], 3)
        self.assertIn('10.00 个百分点', result['lead'])
        self.assertIn('仍在样本区间', result['lead'])
        self.assertIn('收入变化贡献 4.00 万元', result['detail'])
        self.assertIn('余下 12.00 万元', result['detail'])
        self.assertIn('150.00%', result['context'])
        self.assertIn('差额约 10.00 万元', result['tests']['彼得·林奇'])
        self.assertIn('变化约 0.00 元', result['tests']['段永平'])
        self.assertIn('115.00 万元', result['tests']['查理·芒格'])
        self.assertIn('实际收入高于门槛', result['tests']['查理·芒格'])
        self.assertIn('重算的收入低于门槛', result['tests']['查理·芒格'])
        self.assertNotIn('industry_chain', self.report)
        self.assertEqual(result, chain.build(self.report, self.catalog, lambda *_: self.fail('不能重复下载')))

    def test_new_document_replaces_comparison_and_failed_download_is_retryable(self):
        chain.build(self.report, self.catalog, self.load)
        self.catalog.save(None, [listing('300308', 4)], {})
        partial = chain.build(self.report, self.catalog, lambda *_: None)
        self.assertEqual(partial['ready'], 2)
        self.assertIn('不足两家', partial['lead'])
        self.assertFalse(partial['tests'])
        self.assertEqual(next(item for item in partial['rows'] if item['code'] == '300308')['status'], 'unavailable')
        self.assertTrue(chain.build(self.report, self.catalog, self.load)['tests'])

    def test_rejects_synthetic_interim_wrong_company_or_ocr_evidence(self):
        for change in (dict(synthetic=True), dict(disclosure={'code': '300308'}), dict(disclosure={'year': 2024}),
                       dict(interim={'code': '300502', 'year': 2025, 'quarter': 3}), dict(interim_view={'risky': True})):
            self.assertIsNone(chain.build(self.report | change, self.catalog, self.load))
        for change in (dict(method='ocr'), dict(text='行业风险提示：光模块研发'), dict(text='公司主要产品为机器零件')):
            report = filing()
            report['evidence'][-1].update(change)
            self.assertIsNone(chain.build(report, self.catalog))

    def test_does_not_use_mismatched_report_or_mixed_periods(self):
        row = chain.candidate(self.catalog, '300308', 2025)
        self.assertIsNone(chain.public_snapshot(self.report, row, '光模块'))
        for change in (dict(previous_period='2023年度'), dict(page=45), dict(previous='0'), dict(unit='吨'),
                       dict(status='conflict'), dict(current='-3')):
            report = filing('300308')
            report['diagnosis']['facts'][0].update(change)
            self.assertIsNone(chain.public_snapshot(report, row, '光模块'))
        report = filing('300308')
        report['diagnosis']['facts'][1]['current'] = '110'
        self.assertIsNone(chain.public_snapshot(report, row, '光模块'))
        report['diagnosis']['facts'].pop(1)
        snapshot = chain.public_snapshot(report, row, '光模块')
        self.assertNotIn('margin', snapshot)
        self.assertNotIn('spending', snapshot)
        self.assertNotIn('evidence', snapshot)

    def test_rejects_bad_url_ambiguous_issuer_and_wrong_cache(self):
        row = chain.candidate(self.catalog, '002281', 2025)
        for change in (dict(url='https://example.org/test.pdf'), dict(id='333'), dict(date='2026-05-11'),
                       dict(title='2025年年度报告摘要'), dict(disclosed_code='123456')):
            with patch.object(self.catalog, 'company_filings', return_value=[row | change]):
                self.assertIsNone(chain.candidate(self.catalog, '002281', 2025))
        self.catalog.save(None, [listing('002281', 8) | {'orgId': 'another'}], {})
        self.assertIsNone(chain.candidate(self.catalog, '002281', 2025))
        self.catalog.save_chain_snapshot('1', chain.VERSION, dict(code='300502', year=2025, growth=55))
        self.assertEqual(chain.build(self.report, self.catalog)['ready'], 0)

    def test_rounding_must_match_both_columns_and_never_unlocks_margin(self):
        row = chain.candidate(self.catalog, '300308', 2025)
        report = filing('300308')
        sales, statement = report['diagnosis']['facts'][:2]
        sales.update(baseline='调整后')
        statement.update(unit='元', current='1200049.90', previous='999955.00')
        data = chain.public_snapshot(report, row, '光模块')
        self.assertTrue(data['rounded'] and data['adjusted'])
        self.assertNotIn('margin', data)
        statement.update(previous='999949.99')
        self.assertIsNone(chain.public_snapshot(report, row, '光模块'))

    def test_industry_watch_and_roles_are_not_interchangeable(self):
        report = filing('600096', product='磷肥')
        result = chain.build(report, self.catalog)
        self.assertIn('吨价', result['watch'])
        self.assertEqual({row['code'] for row in result['rows'] if row['role'] == '同业'}, {'000422', '002895'})
        self.assertIsNone(chain.build(filing('600096'), self.catalog))
        self.assertIsNone(chain.build(filing('000977'), self.catalog))

    def test_local_endpoint_limits_fetches_and_guests_cannot_invoke_it(self):
        path = '/api/reports/current/industry-chain'
        database, catalog = self.root / 'reports.db', self.root / 'catalog.db'
        with TestClient(create_app(database, catalog_path=catalog, guest_workspaces=True)) as client:
            self.assertEqual(client.post(path).status_code, 403)
        with TestClient(create_app(database, catalog_path=catalog)) as client, patch('app.main.Store.get') as lookup, \
                patch('app.main.download_annual', side_effect=OSError) as download:
            lookup.return_value = self.report | {'synthetic': True}
            self.assertEqual(client.post(path).status_code, 409)
            download.assert_not_called()
            lookup.return_value = self.report
            result = client.post(path)
            self.assertEqual(result.status_code, 200)
            self.assertEqual(result.json()['ready'], 0)
            self.assertEqual(download.call_count, 3)
            self.assertTrue(all(call.args[0]['url'].startswith('https://static.cninfo.com.cn/') for call in download.call_args_list))
