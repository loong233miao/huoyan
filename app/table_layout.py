"""Extract reviewable table candidates from a single physical PDF page."""

import io
from statistics import median

import pdfplumber
from fastapi import HTTPException

from app import ocr
from app.preview import render_page

MAX_TABLES = 8
MAX_ROWS = 100
MAX_COLUMNS = 24
MAX_TEXT = 300


def _table(method, rows, bbox, *, confidence=None):
    columns = max(map(len, rows))
    return {
        'method': method,
        'rows': [[(text or '').strip()[:MAX_TEXT] for text in row[:MAX_COLUMNS]] for row in rows[:MAX_ROWS]],
        'bbox': [round(value, 1) for value in bbox],
        'confidence': confidence,
        'truncated': len(rows) > MAX_ROWS or columns > MAX_COLUMNS
        or any(len(text or '') > MAX_TEXT for row in rows[:MAX_ROWS] for text in row[:MAX_COLUMNS]),
    }


def _merge_words(row, gap):
    merged = []
    for text, left, top, right, bottom, score in row:
        if merged and left - merged[-1][3] < gap:
            old = merged[-1]
            merged[-1] = (f'{old[0]} {text}', old[1], min(old[2], top), max(old[3], right),
                          max(old[4], bottom), min(old[5], score))
        else:
            merged.append((text, left, top, right, bottom, score))
    return merged


def _aligned_tables(cells, method):
    if not cells:
        return []
    height = max(2, median(cell[4] - cell[2] for cell in cells))
    rows = [_merge_words(row, height * 1.55) for row in ocr._bands(cells)]
    tables, run = [], []

    def save_run():
        if len(run) < 3 or len(tables) >= MAX_TABLES:
            return
        flattened = [cell for row in run for cell in row]
        bbox = (min(cell[1] for cell in flattened), min(cell[2] for cell in flattened),
                max(cell[3] for cell in flattened), max(cell[4] for cell in flattened))
        confidence = round(min(cell[5] for cell in flattened), 3) if method == 'ocr_alignment' else None
        tables.append(_table(method, [[cell[0] for cell in row] for row in run], bbox, confidence=confidence))

    for row in rows:
        if run:
            previous = run[-1]
            distance = min(cell[2] for cell in row) - min(cell[2] for cell in previous)
            aligned = len(row) == len(run[0]) and all(
                min(abs(cell[1] - anchor[1]), abs(cell[3] - anchor[3])) <= max(4, height * .65)
                for cell, anchor in zip(row, run[0]))
            if not aligned or distance > height * 4:
                save_run()
                run = []
        if len(row) >= 2:
            run.append(row)
    save_run()
    return tables


def _in_grid(cell, grids):
    horizontal = (cell[1] + cell[3]) / 2
    vertical = (cell[2] + cell[4]) / 2
    return any(left <= horizontal <= right and top <= vertical <= bottom for left, top, right, bottom in grids)


def _text_tables(page):
    if len(page.chars) > 25000 or len(page.edges) > 2000:
        raise HTTPException(422, '此页内容过密，无法可靠识别表格，请查看 PDF 原页。')
    tables, grids = [], []
    for grid in page.find_tables():
        rows = grid.extract()
        if len(rows) < 2 or sum(sum(bool(text and text.strip()) for text in row) >= 2 for row in rows) < 2:
            continue
        tables.append(_table('grid', rows, grid.bbox))
        grids.append(grid.bbox)
        if len(tables) == MAX_TABLES:
            return tables
    words = [(word['text'], word['x0'], word['top'], word['x1'], word['bottom'], 1)
             for word in page.extract_words()]
    tables.extend(_aligned_tables([cell for cell in words if not _in_grid(cell, grids)], 'alignment'))
    return sorted(tables, key=lambda table: table['bbox'][1])[:MAX_TABLES]


def extract_page_tables(data, index):
    try:
        with pdfplumber.open(io.BytesIO(data), pages=[index]) as document:
            if not document.pages:
                raise HTTPException(404, '该 PDF 页面不存在。')
            page = document.pages[0]
            has_text = sum(bool(char['text'].strip()) for char in page.chars) >= 8
            tables = _text_tables(page) if has_text else []
        if not has_text:
            if not ocr.SCAN_LOCK.acquire(timeout=5):
                raise HTTPException(503, '扫描识别正在处理另一页，请稍后重试。')
            try:
                cells = ocr._page_cells(ocr._engine()(render_page(data, index)))
            finally:
                ocr.SCAN_LOCK.release()
            tables = _aligned_tables(cells, 'ocr_alignment')
        return {'page': index, 'space': 'pdf_points' if has_text else 'image_pixels',
                'review_required': True, 'tables': tables}
    except HTTPException:
        raise
    except Exception as error:
        raise HTTPException(422, '本页识别失败，请查看 PDF 原页。') from error
