import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from fastapi.testclient import TestClient

from app.main import create_app
from app.market import MarketUnavailable
from app.market_screen import index
from app.product_review import breakdown, product_review, product_rows


def product(name='产品甲', sales=120, cost=84, share=1, year=2025):
    return dict(SECURITY_CODE='600001', SECUCODE='600001.SH', MAINOP_TYPE='2', ITEM_NAME=name,
                REPORT_DATE=f'{year}-06-30 00:00:00', MAIN_BUSINESS_INCOME=sales, MAIN_BUSINESS_COST=cost, MBI_RATIO=share)


def items(*rows, finance=False):
    return product_rows(rows, 'SH600001', finance)['2025-06-30']


class ProductReviewTests(unittest.TestCase):
    def test_components_reconcile_and_offsets_do_not_become_products(self):
        current = items(product(share=1.2), product('其中：模块', 65, 50, .65), product('分部间抵销', -20, -10, -.2),
                        product('境内') | {'MAINOP_TYPE': '3'}, product('合计'))
        result = breakdown(current, items(product(sales=100, cost=80)), 110)
        self.assertTrue(result['complete'])
        self.assertEqual((result['total'], result['gap'], result['driver']), (100, 10, '产品甲'))
        self.assertEqual(len(result['rows']), 2)
        driver = result['rows'][0]
        self.assertEqual((driver['sales_effect'], driver['margin_effect'], driver['gross_change']), (4, 12, 16))
        self.assertIsNone(result['rows'][1]['margin'])

    def test_uncertain_or_inconsistent_costs_do_not_enter_profit_attribution(self):
        for invalid in [product(cost=None), product() | {'GROSS_RPOFIT_RATIO': .1},
                        product() | {'MAIN_BUSINESS_RPOFIT': 15}, product(cost=float('nan'))]:
            self.assertIsNone(items(invalid)['产品甲']['margin'])
        self.assertIsNone(items(product(), finance=True)['产品甲']['gross'])
        self.assertEqual(items(product(cost=140))['产品甲']['gross'], -20)
        self.assertIsNone(breakdown(items(product()), items(product('旧名')), 120)['rows'][0]['change'])
        self.assertIsNone(breakdown(items(product('其他')), items(product('其他', 100, 80)), 120)['driver'])

    def test_duplicate_wrong_symbol_and_partial_records(self):
        with self.assertRaises(MarketUnavailable):
            items(product() | {'SECUCODE': '600001.SZ'})
        for rows in [(product(), product()), (product(share=.86),), (product(sales=-10),),
                     (product('甲', 10, 4, .5), product('乙', 20, 10, .5))]:
            data = breakdown(items(*rows), {}, 120)
            self.assertFalse(data['complete'])
            self.assertIsNone(data['total'])

    def test_quarter_fallback_is_labelled_and_no_future_or_renamed_product_is_used(self):
        doc = dict(industry='设备', board='sh', date='2025-08-20', document_id='1', revenue=120, url='current')
        docs = {index(2025, 'q3'): dict(doc, date='2025-10-25', document_id='2'), index(2025, 'h1'): doc,
                index(2024, 'h1'): dict(doc, date='2024-08-25', url='prior')}
        with patch('app.product_review.filing_context', return_value=docs), patch('app.product_review.payload') as fetch:
            fetch.return_value = dict(zygcfx=[product(year=2026), product(), product(year=2024, sales=100, cost=80)])
            data = product_review(None, '600001', '2025Q3')
            self.assertEqual((data['period'], data['requested'], data['document']), ('2025Q2', '2025Q3', '2'))
            self.assertEqual(data['rows'][0]['change'], 20)
            self.assertEqual(data['prior_url'], 'prior')
            docs[index(2024, 'h1')]['date'] = '2025-12-01'
            self.assertIsNone(product_review(None, '600001', '2025Q3')['rows'][0]['change'])
            fetch.return_value = dict(zygcfx=[product(year=2026)])
            with self.assertRaises(MarketUnavailable):
                product_review(None, '600001', '2025Q3')

    def test_manual_local_only_no_network_for_unmatched_company(self):
        with TemporaryDirectory() as temp, patch('app.product_review.payload') as fetch:
            root = Path(temp)
            for guest, status in ((True, 403), (False, 503)):
                app = create_app(root / 'empty.db', catalog_path=root / 'catalog.db', guest_workspaces=guest)
                with TestClient(app) as client:
                    self.assertEqual(client.post('/api/market/products/600001?period=2025Q3').status_code, status)
                    self.assertEqual(client.post('/api/market/products/600001?period=2025Q8').status_code, 422)
            fetch.assert_not_called()
