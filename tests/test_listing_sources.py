import tempfile
import unittest
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from app.main import Store, create_app
from app.market import CHINA, MarketUnavailable
from app.listing_sources import ListingScreen, quote_day, tencent_rows, market_caps


class ListingSourcesTest(unittest.TestCase):
    def test_uses_only_complete_raw_ohlc_and_whole_shares(self):
        body = {'code': 0, 'data': {'sz002783': {'day': [['2026-11-18', '7', '7.13', '8', '6', '48032.010'],
                                                          ['2026-11-19', '7', '7.02', '8', '6', '1000']]}}}
        now = datetime(2026, 11, 19, 14, 59, tzinfo=CHINA)
        self.assertEqual(tencent_rows(body, 'sz002783', quote_day(now)), [('2026-11-18', Decimal('7.13'), 4803201)])
        self.assertFalse(tencent_rows(body, 'sz002784', quote_day(now)))
        body['data']['sz002783']['qfqday'] = body['data']['sz002783'].pop('day')
        self.assertFalse(tencent_rows(body, 'sz002783', quote_day(now)))

    def test_market_cap_rejects_wrong_code_or_duplicate_session(self):
        row = {'SECURITY_CODE': '002783', 'TRADE_DATE': '2026-11-18 00:00:00', 'TOTAL_MARKET_CAP': 3560133397.11}
        payload = lambda data: {'success': True, 'result': {'data': data}}
        self.assertEqual(market_caps(payload([row]), '002783', date(2026, 11, 18)), {'2026-11-18': Decimal('3560133397.11')})
        for rows in ([row, row], [row | {'SECURITY_CODE': '000001'}]):
            self.assertEqual(market_caps(payload(rows), '002783', date(2026, 11, 18)), {})

    def test_missing_latest_annual_is_not_replaced_by_an_outdated_one(self):
        class Source:
            def query(self, stock, start, end, *, category):
                old = {'secCode': '002783', 'orgId': 'org', 'announcementTitle': '2024年年度报告',
                       'adjunctUrl': 'finalpage/2025-04-25/1223267846.PDF'}
                return [old], True

        def forbidden(*args):
            raise AssertionError('Do not download old filing as latest after statutory deadline')

        service = ListingScreen(Source(), forbidden)
        with patch('app.listing_sources.trading_data', return_value=([], True, {})):
            result = service.assess({'code': '002783', 'orgId': 'org', 'a_only': True}, {}, datetime(2026, 11, 19, tzinfo=CHINA))
        self.assertIsNone(result['year'])
        self.assertEqual(next(x for x in result['checks'] if x['id'] == 'net_assets')['status'], 'unknown')

    def test_endpoint_enforces_report_ownership_and_returns_data_gaps(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / 'reports.db'
            store = Store(db)
            store.save({'id': 'private-test', 'name': 'test', 'synthetic': False, 'source_type': 'pdf', 'evidence': [],
                        'metrics': [], 'claims': [], 'findings': [], 'created_at': '2026-01-01',
                        'disclosure': {'code': '002783'}})
            with patch('app.main.Market.company', side_effect=MarketUnavailable('upstream is down')) as lookup:
                path = '/api/reports/private-test/listing-rules'
                with TestClient(create_app(db, catalog_path=Path(tmp) / 'catalog.db', guest_workspaces=True)) as visitor:
                    self.assertEqual(visitor.get(path).status_code, 404)
                lookup.assert_not_called()
                with TestClient(create_app(db, catalog_path=Path(tmp) / 'catalog.db')) as local:
                    res = local.get(path)
                    self.assertEqual(res.status_code, 200)
                    self.assertEqual(res.json()['status'], 'unavailable')
