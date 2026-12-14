import io
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from fastapi.testclient import TestClient
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

from app.main import create_app


def sample_pdf(*, grid=False, prose=False):
    writer = PdfWriter()
    page = writer.add_blank_page(width=500, height=400)
    page[NameObject('/Resources')] = DictionaryObject({NameObject('/Font'): DictionaryObject({
        NameObject('/F1'): DictionaryObject({NameObject('/Type'): NameObject('/Font'),
                                            NameObject('/Subtype'): NameObject('/Type1'),
                                            NameObject('/BaseFont'): NameObject('/Helvetica')})})})
    commands = ['BT /F1 11 Tf 1 0 0 1 40 350 Tm (Supplementary disclosure) Tj ET']
    if prose:
        commands.extend(f'BT /F1 11 Tf 1 0 0 1 40 {y} Tm (This sentence has several words.) Tj ET'
                        for y in [300, 275, 250, 225])
    else:
        for y, row in [(300, ('Region', 'Stage', 'Share %')), (275, ('North', 'Active', '31.5')),
                       (250, ('South', 'Pending', '11.6')), (225, ('West', 'Closed', '7.8'))]:
            commands.extend(f'BT /F1 11 Tf 1 0 0 1 {x} {y} Tm ({text}) Tj ET'
                            for x, text in zip([50, 175, 305], row))
        if grid:
            commands.extend(f'40 {y} m 390 {y} l S' for y in [315, 290, 265, 240, 215])
            commands.extend(f'{x} 215 m {x} 315 l S' for x in [40, 165, 295, 390])
    content = DecodedStreamObject()
    content.set_data('\n'.join(commands).encode())
    page[NameObject('/Contents')] = writer._add_object(content)
    stream = io.BytesIO()
    writer.write(stream)
    return stream.getvalue()


class TableLayoutTest(unittest.TestCase):
    def setUp(self):
        tmp = self.enterContext(TemporaryDirectory())
        self.client = self.enterContext(TestClient(create_app(Path(tmp) / 'reports.db',
                                                               catalog_path=Path(tmp) / 'catalog.db')))

    def upload(self, data):
        response = self.client.post('/api/reports/upload', files={'file': ('layout.pdf', data, 'application/pdf')})
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    def table_response(self, report, page=1):
        return self.client.get(f'/api/reports/{report["id"]}/pages/{page}/tables')

    def test_grid_and_borderless_tables_with_unknown_headers(self):
        for grid, method in [(True, 'grid'), (False, 'alignment')]:
            with self.subTest(grid=grid):
                report = self.upload(sample_pdf(grid=grid))
                response = self.table_response(report)
                self.assertEqual(response.status_code, 200, response.text)
                result = response.json()
                self.assertEqual(result['page'], 1)
                self.assertTrue(result['review_required'])
                table, = result['tables']
                self.assertEqual(table['method'], method)
                self.assertEqual(table['rows'][0], ['Region', 'Stage', 'Share %'])
                self.assertEqual(table['rows'][2], ['South', 'Pending', '11.6'])
                self.assertEqual(report['automatic']['extracted_count'], 0)

    def test_prose_and_missing_page(self):
        report = self.upload(sample_pdf(prose=True))
        self.assertEqual(self.table_response(report).json()['tables'], [])
        self.assertEqual(self.table_response(report, 2).status_code, 404)

    def test_scan_cells_keep_confidence_and_original_page(self):
        from app.table_layout import extract_page_tables

        writer = PdfWriter()
        writer.add_blank_page(width=500, height=400)
        stream = io.BytesIO()
        writer.write(stream)
        cells = [(label, x, y, x + 45, y + 12, score)
                 for y, row in [(40, ('Region', 'Share')), (72, ('North', '31.5')), (104, ('South', '11.6'))]
                 for x, label, score in zip([40, 200], row, [.98, .76])]
        with patch('app.ocr._engine') as engine, patch('app.ocr._page_cells', return_value=cells):
            result = extract_page_tables(stream.getvalue(), 1)
        engine.assert_called_once()
        table, = result['tables']
        self.assertEqual(table['method'], 'ocr_alignment')
        self.assertEqual(table['rows'][2], ['South', '11.6'])
        self.assertEqual(table['confidence'], .76)

    def test_status_distinguishes_gateway_from_model_calls(self):
        status = self.client.get('/api/status').json()
        self.assertIn('table_layout', status)
        self.assertFalse(status['agentarts_gateway_verified'])
        with TemporaryDirectory() as tmp, patch.dict('os.environ', {
            'HUOYAN_AGENTARTS_AUTH': 'api_key', 'HUOYAN_AGENTARTS_URL': 'https://example.test/invocations',
            'HUOYAN_AGENTARTS_API_KEY': 'test-only', 'HUOYAN_AGENTARTS_GATEWAY_VERIFIED': '1',
        }), TestClient(create_app(Path(tmp) / 'reports.db', catalog_path=Path(tmp) / 'catalog.db')) as client:
            status = client.get('/api/status').json()
        self.assertTrue(status['agentarts_gateway_verified'])
        self.assertFalse(status['agentarts_connected'])
