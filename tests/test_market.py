import unittest
from tempfile import TemporaryDirectory
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from app.market import annual_reports, classify_title, report_signals, risk_assessment
from app.main import create_app, parse_upload


def disclosure(title, code='838262', org='gfbj0838262', day='2025-04-16', ident='123'):
    return dict(secCode=code, orgId=org, announcementTitle=title, announcementId=ident,
                adjunctUrl=f'finalpage/{day}/{ident}.PDF')


class MarketTest(unittest.TestCase):
    def test_stock_search_supports_initials_and_paginates_all_matches(self):
        from app.market import Market
        market = Market()
        market.directory = {
            '300308': {'code': '300308', 'name': '中际旭创'},
            '600001': {'code': '600001', 'name': '中建信诚'},
            '600002': {'code': '600002', 'name': '中建新材'},
            '600003': {'code': '600003', 'name': '长江电力'},
        }
        market.directory_at = 10**12
        first = market.stocks('ＺＪＸＣ', page=1)
        second = market.stocks('zjxc', page=2)
        self.assertEqual(first['matches'], 3)
        self.assertEqual([r['code'] for r in first['entries']], ['300308', '600001', '600002'])
        self.assertEqual([r['code'] for r in second['entries']], [])

    def test_interim_risk_is_evidence_first_and_cash_decline_is_not_st(self):
        s = {'evidence_id': 'p2', 'page': 2, 'report_id': 'q3'}
        i = {'year': 2026, 'quarter': 3, 'cumulative': {
            'profit': {'value': '-12', 'sources': [s]}, 'cashflow': {'value': '11', 'yoy': '-95.90', 'sources': [s]}},
            'balance': {'equity': {'value': '-40', 'sources': [s]}}}
        data = report_signals({'interim': i, 'profile': {}, 'evidence': []})
        self.assertEqual(data['period'], '2026 年前三季度')
        self.assertEqual({s['id'] for s in data['signals']}, {'profit', 'equity', 'cashflow_drop'})
        self.assertEqual(data['financial_status'], 'signals_found')

    def test_risk_conclusions_distinguish_st_delisting_and_failed_lookup(self):
        cover = [{'keyword': '风险警示', 'status': 'queried'}, {'keyword': '终止上市', 'status': 'queried'}]
        events = [{'kind': 'pending', 'date': '2026-08-01', 'id': '3', 'title': '申请撤销退市风险警示'},
                  {'kind': 'star_st_applied', 'date': '2026-06-01', 'id': '2', 'title': '股票被实施退市风险警示'},
                  {'kind': 'delist_prior_notice', 'date': '2026-07-01', 'id': '1', 'title': '终止上市事先告知'}]
        assessment = risk_assessment(events, cover)
        self.assertEqual(assessment['st']['event']['id'], '2')
        self.assertIn('事先告知', assessment['delisting']['label'])
        self.assertIn('未完成', risk_assessment([], [{'keyword': '风险警示', 'status': 'unavailable'}])['st']['label'])
        self.assertIn('未查到', risk_assessment([], cover)['delisting']['label'])

    def test_scan_text_can_be_opened_but_does_not_supply_amounts(self):
        from test_automatic import TEXT

        class Scan:
            is_encrypted = False
            class Page:
                def extract_text(self):
                    return ""
            pages = [Page()]

        with patch('app.main.PdfReader', return_value=Scan()), patch('app.main.scan_pages', return_value=[{
            'id': 'p1', 'page': 1, 'text': TEXT, 'method': 'ocr', 'section': 'OCR'}]):
            parsed = parse_upload(b'%PDF-', '2025年年度报告.pdf')
        self.assertEqual(parsed['scan_preview'], {'checked': 1, 'recognized': 1})
        self.assertEqual(parsed['automatic']['extracted_count'], 0)
        self.assertFalse(report_signals(parsed)['signals'])

    def test_market_import_only_uses_current_disclosure_and_is_idempotent(self):
        stock = {'code': '920262', 'orgId': 'gfbj0838262', 'name': '太湖雪'}
        rows = annual_reports(stock, [disclosure('2024年年度报告')])
        parsed = {'id': 'new-report', 'profile': {'code': {'value': '838262'}}, 'evidence': []}
        with TemporaryDirectory() as tmp, TestClient(create_app(Path(tmp) / 'test.db')) as client, \
                patch('app.market.Market.company', return_value=stock), \
                patch('app.market.Market.annual', return_value=(rows, True)), \
                patch('app.main.download_annual', return_value=b'%PDF-') as download, \
                patch('app.main.parse_upload', return_value=parsed):
            path = '/api/market/920262/annual/2024'
            self.assertEqual(client.post(path, json={'id': '789'}).status_code, 409)
            self.assertEqual(client.post(path, json={'id': '123', 'url': 'https://example.com'}).status_code, 422)
            self.assertEqual(client.post(path, json={'id': '123'}).json(), {'id': 'new-report', 'created': True})
            self.assertEqual(client.post(path, json={'id': '123'}).json(), {'id': 'new-report', 'created': False})
            self.assertEqual(client.get('/api/market/920262/annual').json()['reports'][0]['report_id'], 'new-report')
            self.assertEqual(download.call_count, 1)

    def test_annual_fulltext_uses_issuer_identity_across_code_change(self):
        stock = {'code': '920262', 'orgId': 'gfbj0838262', 'name': '太湖雪'}
        rows = annual_reports(stock, [
            disclosure('2024年年度报告摘要'), disclosure('2024年年度报告（英文版）'),
            disclosure('2024年年度报告'), disclosure('2024年年度报告（修订稿）', day='2025-05-16', ident='456'),
            disclosure('2025年年度报告', org='other', day='2026-04-16'),
        ])
        self.assertEqual([(r['year'], r['code'], r['disclosed_code'], r['id']) for r in rows],
                         [(2024, '920262', '838262', '456')])

    def test_official_event_states_do_not_confuse_pending_and_decided(self):
        examples = {
            '关于收到股票终止上市决定的公告': 'delist_decision',
            '关于收到终止上市事先告知书的公告': 'delist_prior_notice',
            '关于公司股票可能被终止上市的第六次风险提示公告': 'delist_warning',
            '关于公司股票撤销退市风险警示并继续实施其他风险警示的公告': 'st_applied',
            '关于申请撤销退市风险警示的公告': 'pending',
            '关于公司股票被实施退市风险警示的公告': 'star_st_applied',
            '关于控股子公司股票被实施退市风险警示的公告': 'pending',
            '关于公司股票可能被实施其他风险警示的提示性公告': 'st_warning',
            '关于修订公司章程的公告': None,
        }
        for title, kind in examples.items():
            with self.subTest(title=title):
                self.assertEqual(classify_title(title), kind)

    def test_annual_signals_never_declare_listing_status(self):
        report = {'profile': {'year': {'value': '2025'}}, 'diagnosis': {'facts': [
            {'id': 'profit', 'current': '-12.00', 'unit': '亿元', 'page': 9, 'evidence_id': 'p9'}]}}
        data = report_signals(report)
        self.assertEqual([s['id'] for s in data['signals']], ['profit'])
        self.assertEqual(data['signals'][0]['page'], 9)
        self.assertTrue(data['unavailable'])
        self.assertEqual(report_signals(report | {'synthetic': True})['signals'], [])
