import io
import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from fastapi.testclient import TestClient
from PIL import Image, ImageDraw, ImageFont

from app.main import create_app, parse_upload
from app.ocr import table_candidates
from app.preview import render_page


def cell(text, x0, y, width=75, score=.99):
    return (text, x0, y, x0 + width, y + 20, score)


def table(title='主要会计数据和财务指标', periods=('2025年度', '2024年度'), unit='单位：万元', amount='1,234.56'):
    return [cell(title, 20, 10, 270), cell(unit, 560, 40),
            cell('项目', 20, 80), cell(periods[0], 300, 80, 120), cell(periods[1], 500, 80, 120),
            cell('同比增减', 690, 80, 110), cell('营业收入', 20, 115, 170),
            cell(amount, 318, 115, 100), cell('930.21', 530, 116), cell('32.7%', 704, 115)]


class ScanTest(unittest.TestCase):
    def test_explicit_annual_and_interim_columns(self):
        for periods in (('2025年度', '2024年度'), ('2026年上半年', '2025年上半年'), ('2026年第一季度', '2025年第一季度')):
            with self.subTest(periods=periods):
                fact, = table_candidates(table(periods=periods))
                self.assertEqual((fact['metric'], fact['unit'], fact['current_period'], fact['prior_period']),
                                 ('营业收入', '万元', *periods))
                self.assertEqual((fact['current'], fact['prior']), ('1234.56', '930.21'))

    def test_does_not_guess_bad_amount_or_mismatched_header(self):
        for cells in (table(periods=('2026年上半年', '2025年度')), table(amount='1,234·56'),
                      table(unit='单位：美元'), table(periods=('2023年度', '2025年度')),
                      table() + [cell('99.99', 320, 116)], table() + [cell('币种：港币', 20, 41)],
                      table()[:-2] + [cell('930.21', 530, 116, score=.51), cell('32.7%', 704, 115)],
                      table()[:-2] + [cell('930.21', 630, 116), cell('32.7%', 704, 115)]):
            self.assertEqual(table_candidates(cells), [])

    def test_mixed_pdf_checks_blank_page_and_keeps_evidence_isolated(self):
        class Page:
            def __init__(self, text):
                self.text = text

            def extract_text(self):
                return self.text

        from test_automatic import TEXT
        scan = {'id': 'p2', 'page': 2, 'text': TEXT, 'method': 'ocr', 'section': 'OCR',
                'candidates': table_candidates(table())}
        with patch('app.main.PdfReader') as reader, patch('app.main.scan_pages', return_value=[scan]) as ocr:
            reader.return_value.is_encrypted = False
            reader.return_value.pages = [Page('封面'), Page(''), Page('其他说明')]
            result = parse_upload(b'%PDF-', '扫描财报.pdf')
        ocr.assert_called_once_with(b'%PDF-', [2])
        self.assertEqual([p['page'] for p in result['evidence']], [1, 2, 3])
        self.assertEqual(result['ocr_candidates'][0]['page'], 2)
        self.assertEqual(result['automatic']['extracted_count'], 0)

    @unittest.skipUnless(os.getenv('HUOYAN_TEST_OCR_FONT') or os.name == 'nt', 'Chinese font required')
    def test_actual_image_pdf_returns_three_candidates_and_preview(self):
        stream = io.BytesIO()
        font = ImageFont.truetype(os.getenv('HUOYAN_TEST_OCR_FONT') or 'C:/Windows/Fonts/msyh.ttc', 29)
        with Image.new('RGB', (1200, 850), 'white') as image:
            draw = ImageDraw.Draw(image)
            for y, columns in [(65, [(30, '主要会计数据和财务指标')]), (122, [(890, '单位：万元')]),
                               (186, [(40, '项目'), (620, '2025年度'), (870, '2024年度')]),
                               (255, [(40, '营业收入'), (620, '1,234.56'), (870, '930.21')]),
                               (322, [(40, '归属于上市公司股东的净利润'), (620, '314.56'), (870, '220.59')]),
                               (389, [(40, '经营活动产生的现金流量净额'), (620, '-73.56'), (870, '68.12')])]:
                for x, text in columns:
                    draw.text((x, y), text, fill='black', font=font)
            image.save(stream, 'PDF', resolution=144)
        with TemporaryDirectory() as tmp, TestClient(create_app(Path(tmp) / 'reports.db', catalog_path=Path(tmp) / 'catalog.db')) as client:
            response = client.post('/api/reports/upload', files={'file': ('scan.pdf', stream.getvalue(), 'application/pdf')})
            self.assertEqual(response.status_code, 200, response.text)
            report = response.json()
            self.assertEqual([(r['current'], r['prior'], r['page']) for r in report['ocr_candidates']],
                             [('1234.56', '930.21', 1), ('314.56', '220.59', 1), ('-73.56', '68.12', 1)])
            self.assertEqual(report['automatic']['extracted_count'], 0)
            preview = client.get(f"/api/reports/{report['id']}/pages/1.png")
            self.assertEqual(preview.status_code, 200)
            self.assertTrue(preview.content.startswith(b'\x89PNG'))

    def test_rasterized_public_filing_with_year_columns_and_wrapped_units(self):
        source = next(Path('data/samples/annual-reports').glob('*002281*2025*.pdf'))
        stream = io.BytesIO()
        with Image.open(io.BytesIO(render_page(source.read_bytes(), 8))) as original:
            original.convert('RGB').save(stream, 'PDF', resolution=144, quality=95)
        report = parse_upload(stream.getvalue(), '光迅科技年报第8页的扫描测试.pdf')
        candidates = {row['metric']: (row['current'], row['prior'], row['unit']) for row in report['ocr_candidates']}
        self.assertEqual(candidates['营业收入'], ('11928697127.38', '8272310184.75', '元'))
        self.assertEqual(candidates['归属于上市公司股东的净利润'], ('946320781.21', '661315430.94', '元'))
        self.assertEqual(candidates['经营活动产生的现金流量净额'], ('1627903629.64', '-640940655.47', '元'))
