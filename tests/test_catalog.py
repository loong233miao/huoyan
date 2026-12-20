import unittest
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from fastapi.testclient import TestClient

from app.catalog import Catalog, scan_window
from app.main import create_app


def annual(ident, title='2025年年度报告', day='2026-04-21', code='600519', name='贵州茅台'):
    return dict(orgId='issuer', secCode=code, secName=name, announcementTitle=title,
                adjunctUrl=f'finalpage/{day}/{ident}.PDF')


class CatalogTest(unittest.TestCase):
    def test_short_annual_title_requires_issuer_not_summary(self):
        with TemporaryDirectory() as tmp:
            catalog = Catalog(Path(tmp) / 'catalog.db')
            rows = [annual(1, '贵州茅台酒股份有限公司2025年度报告'), annual(2, '2025年度报告摘要'),
                    annual(3, '其他公司2025年度报告'), annual(4, '贵州茅台子公司2025年度报告'),
                    annual(5, '关于审议2025年度报告'), annual(6, '2025年半年度报告')]
            self.assertEqual(catalog.save(None, rows, {}), 1)
            self.assertEqual(catalog.list('600519', 2025, '', 1, 24)['rows'][0]['id'], '1')

    def test_annual_versions_keep_corrected_filing_without_changing_active_catalog(self):
        with TemporaryDirectory() as tmp:
            catalog = Catalog(Path(tmp) / 'catalog.db')
            catalog.save(None,[annual(1,'贵州茅台酒股份有限公司2025年年度报告','2026-03-20')],{})
            catalog.save(None,[annual(2,'贵州茅台酒股份有限公司2025年年度报告（修订稿）','2026-04-20')],{})
            with catalog.connection() as db:
                versions = db.execute('SELECT document_id,date FROM annual_versions ORDER BY date').fetchall()
            self.assertEqual([(row['document_id'],row['date']) for row in versions],[('1','2026-03-20'),('2','2026-04-20')])
            self.assertEqual(catalog.list('600519',2025,'',1,24)['rows'][0]['id'],'2')

    def test_annual_history_does_not_backfill_new_version_from_active_row(self):
        with TemporaryDirectory() as tmp:
            catalog = Catalog(Path(tmp) / 'catalog.db')
            catalog.save(None,[annual(1,'贵州茅台酒股份有限公司2025年年度报告（修订稿）','2026-04-20')],{})
            with catalog.connection() as db:
                rows = db.execute('SELECT document_id FROM annual_versions').fetchall()
            self.assertEqual([row['document_id'] for row in rows],['1'])

    def test_interim_alias_needs_matching_issuer_and_no_third_party_or_notice(self):
        with TemporaryDirectory() as tmp:
            catalog = Catalog(Path(tmp) / 'catalog.db')
            catalog.save(None, [annual(1, '南方示例材料股份有限公司2025年年度报告')], {})
            rows = [annual(2, '南方示例材料股份有限公司2025年半年度报告', '2025-08-20'),
                    annual(3, '南方示例材料股份有限公司2025年半年度报告', '2025-08-21') | {'orgId': 'other'},
                    annual(4, '关于贵州茅台酒股份有限公司2025年半年度报告', '2025-08-23'),
                    annual(5, '贵州茅台子公司2025年半年度报告', '2025-08-24'),
                    annual(6, '上海示例电子股份有限公司2025年半年度报告', '2025-08-25', '600001', '*ST示例电子') | {'orgId': 'second'}]
            self.assertEqual(catalog.save(None, rows, {}, kind='h1'), 2)
            self.assertEqual({row['id'] for row in catalog.list('', None, '', 1, 10, kind='h1')['rows']}, {'2', '6'})

    def test_tracking_summary_contains_page_refs_not_quotes_or_year_end_comparators(self):
        from app.main import summary
        source = dict(report_id='doc', page=12, evidence_id='p12', quote='原文')
        metric = dict(value='200', previous='120', sources=[source])
        period = dict(year=2025, quarter=1, half_year=False, code='600519', name='贵州茅台', risky=False,
                      cumulative={'revenue': metric}, balance={'inventory': metric, 'receivables': metric})
        with patch('app.main.interim_headline', return_value=''):
            data = summary(dict(id='doc', interim=period))['interim']['tracking']
        self.assertEqual(data['inventory'], dict(value='200', page=12, evidence_id='p12'))
        self.assertEqual(data['receivables']['value'], '200')
        self.assertEqual(data['revenue']['previous'], '120')
        self.assertEqual(data['revenue']['page'], 12)
        self.assertNotIn('原文', str(data))

    def test_tracking_sync_only_keeps_verified_company_and_latest_version(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            stock = dict(code='600519', name='贵州茅台', orgId='issuer')
            rows = [annual(1), annual(2, '2025年年度报告（修订版）', '2026-04-24'),
                    annual(3, '2026年一季报', '2026-04-30'), annual(4, code='600001'),
                    annual(5) | {'orgId': 'wrong'}, None, annual(6, '2025年年度报告摘要')]
            with TestClient(create_app(root / 'reports.db', catalog_path=root / 'catalog.db')) as client, \
                    patch('app.main.Market.company', return_value=stock), \
                    patch('app.main.Market.query', return_value=(rows, True)) as query:
                self.assertTrue(client.get('/api/status').json()['tracking_sync'])
                result = client.post('/api/market/600519/sync')
                self.assertEqual(result.status_code, 200, result.text)
                self.assertEqual(query.call_args.args[0], stock)
                self.assertEqual({row['id'] for row in client.get('/api/market/catalog?kind=all').json()['rows']}, {'2', '3'})
                catalog = Catalog(root / 'catalog.db')
                for kind in ('annual', 'q1', 'h1', 'q3'):
                    self.assertFalse(catalog.windows(kind))
                self.assertEqual(client.post('/api/market/bad/sync').status_code, 422)
                query.return_value = ([annual(7, '2026年一季报', '2026-05-01')], False)
                self.assertEqual(client.post('/api/market/600519/sync').status_code, 503)
                self.assertEqual(client.get('/api/market/catalog?kind=q1').json()['rows'][0]['id'], '3')

    def test_guest_cannot_sync_company(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            with TestClient(create_app(root / 'reports.db', catalog_path=root / 'catalog.db', guest_workspaces=True)) as client:
                self.assertFalse(client.get('/api/status').json()['tracking_sync'])
                self.assertEqual(client.post('/api/market/600519/sync').status_code, 403)

    def test_company_initials_search_keeps_all_matching_issuers_and_filters(self):
        with TemporaryDirectory() as tmp:
            catalog = Catalog(Path(tmp) / 'catalog.db')
            catalog.save('annual', [
                annual(1, code='300308', name='中际旭创'),
                annual(2, code='600001', name='中建信诚') | {'orgId': 'peer'},
                annual(3, code='600002', name='中建新材') | {'orgId': 'other'},
                annual(4, code='600003', name='长江电力') | {'orgId': 'river'},
            ], {})
            catalog.save('q1', [annual(5, '2026年一季报', '2026-04-28', '300308', '中际旭创')], {}, kind='q1')
            pages = [catalog.list(' ＺＪＸＣ ', 2025, '', page, 1) for page in (1, 2, 3)]
            self.assertEqual({p['rows'][0]['code'] for p in pages}, {'300308', '600001', '600002'})
            self.assertEqual([p['total'] for p in pages], [3, 3, 3])
            self.assertEqual([r['id'] for r in catalog.list('zjxc', 2026, '', 1, 24, kind='q1')['rows']], ['5'])
            self.assertEqual([r['id'] for r in catalog.list('cjdl', 2025, '', 1, 24)['rows']], ['4'])

    def test_company_brief_can_read_verified_official_filing_without_import(self):
        from types import SimpleNamespace
        from test_periodic import Q3, report
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            catalog = Catalog(root / 'catalog.db')
            for i, year in enumerate((2025, 2026), 1):
                catalog.save(str(i), [annual(i, f'{year}年半年度报告', f'{year}-08-28', '002685', '华东重机')], {}, kind='h1')
            texts = ['证券代码：002685 证券简称：华东重机 公告编号：2026-02\n2026年半年度报告',
                     '公司所属的行业为装备制造行业。\n公司的主营业务为港口机械设备的研发与销售。']
            pdf = SimpleNamespace(is_encrypted=False, pages=[SimpleNamespace(extract_text=lambda t=t: t) for t in texts])
            q3 = '\n'.join(e['text'] for e in report('第三季度报告', Q3)['evidence']).encode()
            with TestClient(create_app(root / 'reports.db', catalog_path=root / 'catalog.db')) as client, \
                    patch('app.main.download_annual', return_value=b'%PDF-test') as download, \
                    patch('app.main.PdfReader', return_value=pdf), \
                    patch('app.main.lookup_public_profile', return_value={
                        'industry': {'value': '不能覆盖财报'}, 'competition': {'value': '公开概况', 'origin': 'public_profile'},
                    }) as public:
                rid = client.post('/api/reports/upload', files={'file': ('q3.txt', q3)}).json()['id']
                data = client.get(f'/api/reports/{rid}/company-brief').json()
                self.assertEqual(data['fields']['industry']['value'], '装备制造行业')
                self.assertTrue(data['fields']['industry']['url'].endswith('/2.PDF'))
                self.assertEqual(data['fields']['industry']['page'], 2)
                self.assertEqual(data['fields']['competition']['value'], '公开概况')
                self.assertEqual([r['id'] for r in client.get('/api/reports').json()], [rid])
                self.assertEqual(client.get(f'/api/reports/{rid}/company-brief').json(), data)
                download.assert_called_once()
                public.assert_called_once_with('002685')

    def test_catalog_echoes_applied_kind_and_never_lists_other_periods(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            db = root / 'catalog.db'
            catalog = Catalog(db)
            catalog.save('annual', [annual(1)], {})
            catalog.save('q1', [annual(2, '2025年第一季度报告', '2025-04-30')], {}, kind='q1')
            catalog.save('h1', [annual(3, '2025年半年度报告', '2025-08-30')], {}, kind='h1')
            with TestClient(create_app(root / 'reports.db', catalog_path=db)) as client:
                for kind in ('q1', 'h1'):
                    result = client.get(f'/api/market/catalog?kind={kind}&board=sh').json()
                    self.assertEqual(result['kind'], kind)
                    self.assertEqual([row['kind'] for row in result['rows']], [kind])

    def test_current_day_window_is_not_reused_after_month_end(self):
        from scripts.sync_catalog import reusable_window

        end = date(2026, 8, 31)
        today = date(2026, 9, 1)
        self.assertFalse(reusable_window('2026-08-31T10:30:00+08:00', end, today))
        self.assertTrue(reusable_window('2026-09-01T09:00:00+08:00', end, today))
        self.assertFalse(reusable_window(None, end, today))
        self.assertFalse(reusable_window('2026-09-01T09:00:00+08:00', today, today))

    def test_revised_legacy_code_interim_pairs_with_canonical_code(self):
        from test_periodic import H1, Q1, Q3, report

        with TemporaryDirectory() as tmp:
            path = Path(tmp)
            db = path / 'catalog.db'
            catalog = Catalog(db)
            directory = {'issuer': {'code': '920262', 'name': '太湖雪'}}
            docs = [
                (1, 'q3', '2026年第三季度报告（修订稿）', '2026-10-30', '838262', Q3),
                (2, 'h1', '2026年半年度报告', '2026-08-28', '920262', H1),
                (3, 'q1', '2026年第一季度报告', '2026-04-28', '920262', Q1),
            ]
            from types import SimpleNamespace
            pdfs = []
            for ident, kind, title, day, code, table in docs:
                catalog.save(kind, [annual(ident, title, day, code, '太湖雪')], directory, kind=kind)
                texts = [e['text'].replace('华东重机', '太湖雪') for e in report(title[5:], table, code=code)['evidence']]
                pdfs.append(SimpleNamespace(is_encrypted=False, pages=[SimpleNamespace(extract_text=lambda text=text: text) for text in texts]))
            with TestClient(create_app(path / 'reports.db', catalog_path=db)) as client, \
                    patch('app.main.download_annual', return_value=b'%PDF-'), patch('app.main.PdfReader', side_effect=pdfs):
                response = client.post('/api/market/interim', json={'id': '1'})
                self.assertEqual(response.status_code, 200, response.json())
                route = '/api/reports/' + response.json()['id']
                detail = client.get(route).json()
                self.assertEqual(detail['interim']['code'], '838262')
                self.assertEqual(detail['interim_view']['code'], '920262')
                self.assertEqual({r['id'] for r in detail['interim_view']['official_companions']}, {'2', '3'})
                for ident in ('2', '3'):
                    self.assertEqual(client.post('/api/market/interim', json={'id': ident}).status_code, 200)
                self.assertEqual(client.get(route).json()['interim_view']['rows'][0]['qoq'], '-20.00')

    def test_prior_filing_supplies_missing_trend_points_without_importing_it(self):
        from app.main import Store, parse_upload
        from app.market import MarketUnavailable
        from app.periodic import VERSION
        from test_periodic import report

        def filing(year, amounts):
            table = ('单位：千元 币种：人民币\n项目 本报告期 本报告期比上年同期增减变动幅度(%) '
                     '年初至报告期末 年初至报告期末比上年同期增减变动幅度(%)\n'
                     '归属于上市公司股东的扣除非经常性损益的净利润 ' + amounts)
            text = '\n'.join(page['text'] for page in report('第三季度报告', table)['evidence'])
            return parse_upload(text.replace('2026年', f'{year}年').encode(), 'test.txt') | {'source_type': 'pdf'}

        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            catalog = Catalog(root / 'catalog.db')
            catalog.save('q3', [annual(15, '2025年第三季度报告', '2025-10-30', '002685', '华东重机')], {}, kind='q3')
            current = filing(2026, '300 50.0 1,100 10.0')
            prior = filing(2025, '200 不适用 1,000 不适用')
            store = Store(root / 'reports.db')
            store.save(current)
            route = '/api/reports/' + current['id']
            with TestClient(create_app(root / 'reports.db', catalog_path=root / 'catalog.db')) as client, \
                    patch('app.main.download_annual', return_value=b'%PDF-test') as download, \
                    patch('app.main.parse_upload', return_value=prior) as parse:
                self.assertEqual(client.get(route).json()['interim_view']['trend_bases']['status'], 'pending')
                download.assert_not_called()
                download.side_effect = MarketUnavailable('offline')
                self.assertEqual(client.get(route + '/trend-bases').json()['status'], 'unavailable')
                download.side_effect = None
                parse.return_value = current
                self.assertEqual(client.get(route + '/trend-bases').json()['status'], 'conflict')
                self.assertIsNone(catalog.cached_trend_period('15', VERSION))
                parse.return_value = prior
                result = client.get(route + '/trend-bases').json()
                self.assertEqual(result['status'], 'checked')
                self.assertEqual(result['rows']['deducted_profit']['value'], '200000.00')
                total = result['cumulative']['deducted_profit']
                self.assertEqual(total['value'], '1000000.00')
                self.assertEqual(total['source'], {'page': 1, 'year': 2025, 'url': 'https://static.cninfo.com.cn/finalpage/2025-10-30/15.PDF'})
                self.assertNotIn('quote', str(catalog.cached_trend_period('15', VERSION)))
                self.assertIsNone(catalog.cached_trend_period('15', 'old-parser'))
                download.reset_mock()
                self.assertEqual(client.get(route).json()['interim_view']['trend_bases'], result)
                self.assertEqual(len(client.get('/api/reports').json()), 1)
                store.save(prior)
                local = client.get(route).json()['interim_view']['trend_bases']
                self.assertEqual(local['cumulative']['deducted_profit']['source']['report_id'], prior['id'])
                download.assert_not_called()

    def test_official_interim_import_validates_identity_and_recovers_existing_report(self):
        from test_periodic import Q3, report
        with TemporaryDirectory() as tmp:
            path = Path(tmp)
            db = path / 'catalog.db'
            catalog = Catalog(db)
            catalog.save('q3', [annual(12, '2026年三季度报告', '2026-10-30', '002685', '华东重机'),
                                annual(13, '2026年三季度报告', '2026-10-30', '300308', '中际旭创') | {'orgId': 'peer'}], {}, kind='q3')
            catalog.save('q1', [annual(14, '2026年一季度报告', '2026-04-29', '002685', '华东重机')], {}, kind='q1')
            class Pdf:
                is_encrypted = False
                class Page:
                    def __init__(self, text): self.text = text
                    def extract_text(self): return self.text
                pages = []
            pdf = Pdf()
            pdf.pages = [Pdf.Page(e['text']) for e in report('第三季度报告', Q3)['evidence']]
            with TestClient(create_app(path / 'reports.db', catalog_path=db)) as client, \
                    patch('app.main.download_annual', return_value=b'%PDF-'), patch('app.main.PdfReader', return_value=pdf):
                self.assertEqual(client.get('/api/market/catalog?kind=quarter&year=2026').json()['total'], 3)
                self.assertEqual(client.post('/api/market/interim', json={'id': '13'}).status_code, 422)
                self.assertEqual(client.post('/api/market/interim', json={'id': '999'}).status_code, 404)
                result = client.post('/api/market/interim', json={'id': '12'}).json()
                detail = client.get('/api/reports/' + result['id']).json()
                self.assertEqual(detail['interim']['code'], '002685')
                self.assertEqual([r['id'] for r in detail['interim_view']['official_companions']], ['14'])
                self.assertEqual(client.post('/api/market/interim', json={'id': '12'}).json(), {'id': result['id'], 'created': False})

    def test_mixed_catalog_preserves_each_period_and_excludes_summaries(self):
        with TemporaryDirectory() as tmp:
            catalog = Catalog(Path(tmp) / 'catalog.db')
            catalog.save('annual', [annual(1)], {})
            catalog.save('q1', [annual(2, '2025年一季度报告', '2025-04-29')], {}, kind='q1')
            catalog.save('h1', [annual(3, '贵州茅台酒股份有限公司2025年半年度报告', '2025-08-30'),
                                annual(4, '2025年半年度报告摘要', '2025-08-31')], {}, kind='h1')
            catalog.save('q3', [annual(5, '2025年三季报', '2025-10-30'),
                                annual(6, '2025年第三季度报告（更正后）', '2025-11-05'),
                                annual(7, '关于2025年第三季度报告的更正公告', '2025-11-06')], {}, kind='q3')
            result = catalog.list('茅台', 2025, 'sh', 1, 24, kind='all')
            self.assertEqual({r['kind']: r['id'] for r in result['rows']}, {'annual':'1','q1':'2','h1':'3','q3':'6'})
            self.assertEqual(catalog.list('', 2025, '', 1, 24, kind='q3')['total'], 1)
            self.assertIsNone(catalog.record('5'))

    def test_latest_report_excludes_abstracts_and_find_by_code_or_name(self):
        with TemporaryDirectory() as tmp:
            catalog = Catalog(Path(tmp) / 'catalog.db')
            count = catalog.save('window', [annual(1), annual(2, '2025年年度报告（更正后）', '2026-05-01'),
                                             annual(3, '2025年年度报告摘要', '2026-05-01')], {})
            self.assertEqual(count, 2)
            for q in ('600519', '茅台', ''):
                result = catalog.list(q, 2025, '', 1, 24)
                self.assertEqual((result['total'], result['rows'][0]['id']), (1, '2'))
            self.assertEqual(catalog.list('%', 2025, '', 1, 24)['total'], 0)

    def test_repeated_pages_do_not_mark_coverage_complete(self):
        rows = [annual(i) for i in range(30)]
        with self.assertRaisesRegex(RuntimeError, 'pagination'):
            scan_window(date(2026, 4, 21), date(2026, 4, 21), '', lambda _: {'totalAnnouncement': 55, 'announcements': rows})

    def test_route_paginates_and_filters_without_loading_all_rows(self):
        with TemporaryDirectory() as tmp:
            db = Path(tmp) / 'catalog.db'
            catalog = Catalog(db)
            catalog.save('window', [annual(i, code=f'600{i:03}', name=f'测试证券{i}') | {'orgId': str(i)}
                                    for i in range(30)], {})
            with TestClient(create_app(Path(tmp) / 'reports.db', catalog_path=db)) as client:
                result = client.get('/api/market/catalog?year=2025&board=sh&page=2').json()
                self.assertEqual((result['total'], len(result['rows']), result['complete']), (30, 6, False))
                self.assertIsNone(result['rows'][0]['report_id'])
                self.assertEqual(client.get('/api/market/catalog?board=bj').json()['total'], 0)
