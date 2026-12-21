import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from fastapi.testclient import TestClient

from app.catalog import Catalog
from app.main import create_app
from app.market_facts import TABLES, prepare, read_table, refresh, retry_gaps
from app.market_screen import analyze, compare, index, peer_stats, profit_bridge, quarterly, screen, trailing


def fact(revenue, profit=10, core=8, cash=10, industry='电子'):
    return dict(revenue=revenue, profit=profit, core=core, cash=cash, capex=2, inventory=20, receivables=15,
                industry=industry, document_id='1', code='600001', name='南方示例', board='sh', year=2025, kind='h1', url='')


class MarketScreenTest(unittest.TestCase):
    def test_quarter_ttm_cross_year_and_missing(self):
        history = {0: fact(100), 1: fact(230), 2: fact(370), 3: fact(520), 4: fact(130), 5: fact(300)}
        self.assertEqual(quarterly(history, 3)['revenue'], 150)
        self.assertEqual(trailing(history, 3)['revenue'], 520)
        self.assertEqual(trailing(history, 5)['revenue'], 590)
        self.assertAlmostEqual(analyze(history, 4)['qoq']['revenue'], -100 * 20 / 150)
        self.assertAlmostEqual(analyze(history, 4)['yoy']['revenue'], 30)
        del history[4]
        self.assertIsNone(quarterly(history, 5)['revenue'])
        self.assertEqual(trailing(history, 5)['revenue'], 590)
        del history[1]
        self.assertIsNone(trailing(history, 5)['revenue'])
        self.assertIsNone(analyze(history, 5)['yoy']['revenue'])

    def test_turn_profit_recovery_and_finance_exclusion(self):
        history = {0: fact(100), 1: fact(200, 8, 14), 3: fact(400, 16, cash=-10),
                   4: fact(85), 5: fact(205, 18, 12, -30) | {'inventory': 30, 'receivables': 40}}
        row = analyze(history, 5)
        self.assertEqual(set(row['flags']), {'turn', 'recovery', 'diverge', 'cash', 'inventory', 'receivables'})
        self.assertIsNone(row['yoy']['profit'])
        self.assertEqual(row['yoy']['revenue'], 20)
        for sector in ('银行Ⅱ', '保险Ⅱ', '证券Ⅱ', '多元金融', None):
            history[5]['industry'] = sector
            self.assertEqual(set(analyze(history, 5)['flags']), {'turn', 'recovery', 'diverge'})

    def test_peer_median_excludes_self_and_small_groups(self):
        self.assertEqual(peer_stats([1, 2, 3], 2)['median'], None)
        self.assertEqual(peer_stats([1, 2, 2, 6, 9], 2)['median'], 4)
        self.assertEqual(peer_stats([1, 2, 3, 5], None), dict(count=4, median=2.5, gap=None))
        rows = [analyze({0: fact(100), 4: fact(value)}, 4) for value in (105, 110, 150, 500)]
        rows.append(analyze({0: fact(100), 4: fact(800, industry='家电')}, 4))
        compare(rows)
        self.assertEqual(rows[3]['peers']['revenue']['median'], 10)
        self.assertIn('ahead', rows[3]['flags'])
        self.assertIsNone(rows[4]['peers']['revenue']['median'])

    def test_profit_bridge_reconciles_and_rejects_zero_sales(self):
        self.assertEqual(profit_bridge(fact(150, 12), fact(100, 10)),
                         dict(sales=5, margin=-3, change=2, current=8, prior=10))
        self.assertIsNone(profit_bridge(fact(0), fact(100)))

    def test_public_source_rejects_repeated_pages_dates_and_invalid_amounts(self):
        source = dict(SECURITY_CODE='600001', ORG_CODE='org', INDUSTRY_NAME='行业', REPORT_DATE='2025-03-31',
                      NOTICE_DATE='2025-04-25', TOTAL_OPERATE_INCOME=100, PARENT_NETPROFIT=1, DEDUCT_PARENT_NETPROFIT=None)

        def load(rows, count):
            return read_table('INCOME', '2025-03-31', lambda url: {'result': dict(data=rows, count=count)}, lambda delay: None)

        self.assertIsNone(load([source], 1)['600001'][3]['core'])
        for rows, count in [([source, source], 2), ([source], 2), ([source | {'NOTICE_DATE': '2099-01-01'}], 1),
                            ([source | {'PARENT_NETPROFIT': float('nan')}], 1), ([source | {'REPORT_DATE': '2024-03-31'}], 1)]:
            with self.assertRaises(ValueError):
                load(rows, count)

    def test_catalog_binding_revision_and_no_workspace_import(self):
        with TemporaryDirectory() as temp:
            root = Path(temp)
            catalog = Catalog(root / 'catalog.db')
            prepare(catalog)
            filing = dict(orgId='issuer', secCode='600001', secName='南方示例', announcementTitle='2025年一季度报告',
                          adjunctUrl='finalpage/2025-04-20/111.PDF')
            catalog.save(None, [filing], {}, kind='q1')

            def read(table, period):
                notice = '2025-04-22' if table == 'BALANCE' else '2025-04-20'
                return {'600001': ('org', notice, '电子', {key: fact(100)[key] for key in TABLES[table]})}

            self.assertEqual(refresh(catalog, 2025, 'q1', read), (1, 1))
            with catalog.connection() as db:
                db.execute('DELETE FROM market_facts')
            self.assertEqual(screen(catalog, q='600001')['unmatched_count'], 1)
            self.assertEqual(retry_gaps(catalog, 2025, 'q1', lambda table, period, codes: {}), {'三表代码未唯一匹配': 1})
            self.assertEqual(retry_gaps(catalog, 2025, 'q1', lambda table, period, codes: read(table, period)), {'匹配': 1})
            self.assertEqual(retry_gaps(catalog, 2025, 'q1'), {})
            self.assertEqual(refresh(catalog, 2025, 'q1', read), (1, 1))
            self.assertFalse(screen(catalog, code='600001')['history'][0]['revisions'])
            with catalog.connection() as db:
                db.execute('UPDATE market_facts SET profit=0')
            refresh(catalog, 2025, 'q1', read)
            self.assertEqual(screen(catalog, code='600001')['history'][0]['revisions'][0]['amounts'], {'profit': 0})
            with self.assertRaises(ValueError):
                refresh(catalog, 2025, 'q1', lambda table, period: {} if table == 'BALANCE' else read(table, period))
            self.assertEqual(screen(catalog, q='nfsL', board='sh')['total'], 1)
            self.assertEqual(screen(catalog, industry='家电')['total'], 0)
            self.assertEqual(screen(catalog, signal='ahead')['total'], 0)
            self.assertEqual(index(2025, 'annual') + 1, index(2026, 'q1'))
            with TestClient(create_app(root / 'empty.db', catalog_path=catalog.path)) as client, patch('app.market.fetch') as network:
                self.assertEqual(client.get('/api/market/screen').json()['single'], 1)
                self.assertEqual(client.get('/api/market/screen?period=2025Q5').status_code, 422)
                self.assertEqual(client.get('/api/market/screen?signal=unknown').status_code, 422)
                detail = client.get('/api/market/screen/600001?period=2025Q1').json()
                self.assertEqual(detail['history'][0]['notice']['BALANCE'], '2025-04-22')
                self.assertEqual(detail['row']['quarter']['revenue'], 100)
                with patch('app.main.closing_value', return_value=dict(date='2025-04-18', yuan='1000000000')) as lookup:
                    quote = client.post('/api/market/closing-value/600001?period=2025Q1&basis=disclosure')
                    self.assertEqual(quote.status_code, 200, quote.text)
                    self.assertEqual(quote.json()['document'], '111')
                    self.assertEqual(quote.json()['code'], detail['row']['code'])
                    self.assertEqual(lookup.call_args.args[1].isoformat(), '2025-04-20')
                check = client.get('/api/market/follow-up/600001?period=2025Q1').json()
                self.assertEqual(check['status'], 'pending')
                self.assertEqual(check['period'], '2025Q2')
                self.assertEqual(check['original'], detail['review']['checks'])
                self.assertEqual(check['basis'], detail['basis'])
                self.assertEqual([item['period'] for item in check['periods']], ['2025Q2', '2025Q3', '2025Q4', '2026Q1'])
                self.assertTrue(all(item['status'] == 'pending' for item in check['periods']))
                self.assertEqual(client.get('/api/market/follow-up/600001?period=2024Q4').json()['period'], '2025Q1')
                self.assertEqual(client.get('/api/market/follow-up/600001?period=2025Q0').status_code, 422)
                catalog.save(None, [filing | {'announcementTitle': '2025年三季报', 'adjunctUrl': 'finalpage/2025-10-24/113.PDF'}], {}, kind='q3')

                def later(table, period):
                    return {'600001': ('org', '2025-10-24', '电子', {key: fact(200)[key] for key in TABLES[table]})}

                refresh(catalog, 2025, 'q3', later)
                self.assertEqual(client.get('/api/market/follow-up/600001?period=2025Q1').json()['status'], 'pending')
                catalog.save(None, [filing | {'announcementTitle': '2025年半年报', 'adjunctUrl': 'finalpage/2025-08-20/114.PDF'}], {}, kind='h1')
                route = '/api/market/follow-up/600001?period=2025Q1'
                self.assertIsNone(client.get(route).json()['periods'][1]['quarter']['revenue'])
                with patch('app.market.Market.company', return_value=dict(code='600001', orgId='issuer', name='南方示例')), \
                        patch('app.market.Market.query', return_value=([], True)), \
                        patch('app.market_screen.read_table', side_effect=lambda table, period, codes: later(table, period)):
                    supplemented = client.post(route).json()
                    self.assertEqual(supplemented['periods'][0]['quarter']['revenue'], 100)
                    self.assertEqual(supplemented['periods'][1]['quarter']['revenue'], 0)
                    self.assertEqual(client.get(route).json()['status'], 'pending')
                with TestClient(create_app(root / 'guest.db', catalog_path=catalog.path, guest_workspaces=True)) as guest:
                    self.assertEqual(guest.post(route).status_code, 403)
                    self.assertEqual(guest.post('/api/market/forensics/600001?period=2025Q1').status_code, 403)
                refresh(catalog, 2025, 'h1', later)
                checked = client.get('/api/market/follow-up/600001?period=2025Q1').json()
                self.assertEqual(checked['status'], 'ready')
                self.assertEqual(checked['document'], '114')
                self.assertFalse(checked['checks'])
                self.assertFalse(client.get('/api/market/catalog?kind=q1').json()['rows'][0]['report_id'])
                catalog.save(None, [filing | {'adjunctUrl': 'finalpage/2025-05-01/112.PDF'}], {}, kind='q1')
                self.assertEqual(client.get('/api/market/screen/600001?period=2025Q1').status_code, 404)
                self.assertEqual(client.post('/api/market/closing-value/600001?period=2025Q1').status_code, 404)
                self.assertEqual(client.get('/api/market/screen?period=2025Q1').json()['matched'], 0)
                self.assertEqual(client.get('/api/market/follow-up/600001?period=2025Q1').json()['status'], 'unavailable')
                network.assert_not_called()
