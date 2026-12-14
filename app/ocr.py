"""Bounded local OCR and conservative table reading for image-only PDF pages."""

import logging
import re
import unicodedata
from functools import lru_cache
from pathlib import Path
from statistics import median
from threading import Lock

from app.preview import render_page

SCAN_LOCK = Lock()
SCAN_LIMIT = 16
MIN_CONFIDENCE = .90
LOG = logging.getLogger(__name__)
TITLE = re.compile(r'^(?:[一二三四五六七八九十0-9]+[、.])?主要会计数据(?:和|及)财务指标$')
UNIT = re.compile(r'^(?:金额)?单位:(?:人民币)?(亿元|万元|元)(?:币种:人民币)?$')
FOREIGN = re.compile(r'币种:(?!人民币)|港元|港币|美元|欧元|日元|新台币')
PERIOD = re.compile(r'(20\d{2})年(度|第一季度|第二季度|第三季度|第四季度|上半年|半年度|前三季度)')
AMOUNT = re.compile(r'[-+]?(?:[0-9]{1,18}|[0-9]{1,3}(?:,[0-9]{3}){1,5})(?:\.[0-9]{1,4})?')
METRIC = re.compile(r'(营业总?收入|归属于上市公司股东的(?:扣除非经常性损益的)?净利润|归母净利润|扣非归母净利润|经营活动产生的现金流量净额)(?:\((亿元|万元|元)\))?')
YEAR = re.compile(r'(20\d{2})年')


def _compact(text):
    return re.sub(r'\s+', '', unicodedata.normalize('NFKC', text)).replace('−', '-')


def _bands(cells):
    centers = lambda c: (c[2] + c[4]) / 2
    height = median(c[4] - c[2] for c in cells)
    bands = []
    for cell in sorted(cells, key=centers):
        if not bands or centers(cell) - centers(bands[-1][0]) > .50 * height:
            bands.append([])
        bands[-1].append(cell)
    return [sorted(row, key=lambda c: c[1]) for row in bands]


def _candidate(label, unit, periods, amounts, confidence):
    return {'metric': label, 'unit': unit, 'current_period': periods[0], 'prior_period': periods[1],
            'current': amounts[0][0].replace(',', ''), 'prior': amounts[1][0].replace(',', ''),
            'confidence': round(min([confidence, *(c[5] for c in amounts)]), 3)}


def _annual_columns(rows, index):
    """Three consecutive years and a growth column, with units on the metric labels."""
    header = rows[index]
    if any(c[5] < MIN_CONFIDENCE for c in header):
        return []
    years = [int(YEAR.fullmatch(header[i][0])[1]) for i in (0, 1, 3)]
    if years != [years[0], years[0] - 1, years[0] - 2]:
        return []
    before = [c for row in rows[max(0, index - 5):index] for c in row]
    if not any(TITLE.fullmatch(c[0]) and c[5] >= MIN_CONFIDENCE for c in before):
        return []
    def center_x(cell):
        return (cell[1] + cell[3]) / 2

    centers = [center_x(c) for c in header]
    edges = [(left + right) / 2 for left, right in zip(centers, centers[1:])]
    height = median(c[4] - c[2] for c in header)
    cells = []
    for row in rows[index + 1:index + 24]:
        if any(re.fullmatch(r'20\d{2}年末', c[0]) or TITLE.fullmatch(c[0])
               or re.match(r'^(?:金额)?单位:', c[0]) for c in row):
            break
        cells.extend(row)
    # Group by the growth row. This lets the label span two lines without merging digits.
    growth_cells = [c for c in cells if edges[1] < center_x(c) < edges[2]
                    and re.fullmatch(r'[-+]?\d+(?:\.\d+)?%', c[0])]
    if not growth_cells:
        return []
    anchors = [(c[2] + c[4]) / 2 for c in growth_cells]
    results = []
    for i, anchor in enumerate(anchors):
        lower = max(anchor - height * 1.3, (anchors[i - 1] + anchor) / 2) if i else anchor - height * 1.3
        upper = min(anchor + height * 1.3, (anchors[i + 1] + anchor) / 2) if i + 1 < len(anchors) else anchor + height * 1.3
        row = [c for c in cells if lower <= (c[2] + c[4]) / 2 < upper]
        labels = [c for c in row if c[3] < header[0][1]]
        label = METRIC.fullmatch(''.join(c[0] for c in sorted(labels, key=lambda c: c[2])))
        if not label or not label[2] or any(c[5] < MIN_CONFIDENCE for c in labels):
            continue
        amounts = sorted((c for c in row if c not in labels and center_x(c) < edges[1]), key=center_x)
        if (len(amounts) != 2 or not all(c[5] >= MIN_CONFIDENCE and AMOUNT.fullmatch(c[0]) for c in amounts)
                or not (max(c[3] for c in labels) <= amounts[0][1] < center_x(amounts[0]) < edges[0]
                        <= center_x(amounts[1]) < edges[1] and amounts[0][3] < amounts[1][1]
                        and amounts[1][3] < growth_cells[i][1])
                or any(abs((c[2] + c[4]) / 2 - anchor) > height * .6 for c in amounts)):
            continue
        results.append(_candidate(label[1], label[2], [header[0][0], header[1][0]], amounts,
                                  min(c[5] for c in [*header, *labels])))
    return [r for r in results if sum(x['metric'] == r['metric'] for x in results) == 1]


def table_candidates(cells):
    """One unambiguous key-indicator table per page. Coordinates are (left, top, right, bottom)."""
    cells = [(_compact(c[0]), *c[1:]) for c in cells if c[3] > c[1] and c[4] > c[2] and _compact(c[0])]
    if not cells or any(FOREIGN.search(c[0]) for c in cells):
        return []
    rows = _bands(cells)
    headers = [i for i, row in enumerate(rows) if len(row) >= 3 and row[0][0] in ('项目', '主要会计数据')
               and PERIOD.fullmatch(row[1][0]) and PERIOD.fullmatch(row[2][0])]
    annual = [i for i, row in enumerate(rows) if len(row) == 4 and row[2][0] == '本年比上年增减'
              and all(YEAR.fullmatch(row[j][0]) for j in (0, 1, 3))]
    if len(headers) + len(annual) != 1:
        return []
    if annual:
        return _annual_columns(rows, annual[0])
    index = headers[0]
    header = rows[index]
    if any(c[5] < MIN_CONFIDENCE for c in header) or any(not re.fullmatch(r'(?:本年比上年|同比)?增减(?:变动)?(?:\(%\))?', c[0]) for c in header[3:]):
        return []
    first, second = (PERIOD.fullmatch(c[0]) for c in header[1:3])
    if int(first[1]) - int(second[1]) != 1 or first[2] != second[2]:
        return []
    before = [c for row in rows[max(0, index - 5):index] for c in row]
    if not any(TITLE.fullmatch(c[0]) and c[5] >= MIN_CONFIDENCE for c in before):
        return []
    units = [c for c in before if re.match(r'^(?:金额)?单位:', c[0])]
    if len(units) != 1 or not UNIT.fullmatch(units[0][0]) or units[0][5] < MIN_CONFIDENCE:
        return []
    unit = UNIT.fullmatch(units[0][0])[1]
    anchors = [(c[1] + c[3]) / 2 for c in header]
    if len(header) < 4:
        anchors.append(anchors[2] + anchors[2] - anchors[1])
    edges = [(a + b) / 2 for a, b in zip(anchors, anchors[1:])]
    out = {}
    duplicates = set()
    for row in rows[index + 1:index + 19]:
        if any(re.match(r'^(?:(?:金额)?单位:|币种:)', c[0]) or TITLE.fullmatch(c[0]) for c in row):
            break
        label = METRIC.fullmatch(row[0][0])
        if not label or row[0][3] >= header[1][1] or row[0][5] < MIN_CONFIDENCE or label[2] not in (None, unit):
            continue
        # Each amount must occupy its own column. A joined, overlapping or shifted cell is rejected.
        amounts = []
        for left, right in zip(edges[:2], edges[1:3]):
            column = [c for c in row[1:] if c[3] > left and c[1] < right]
            if len(column) != 1:
                break
            c = column[0]
            if c[1] < max(left, row[0][3]) or c[3] > right or c[5] < MIN_CONFIDENCE or not AMOUNT.fullmatch(c[0]):
                break
            amounts.append(c)
        if len(amounts) != 2 or abs(amounts[0][4] - amounts[1][4]) > (row[0][4] - row[0][2]) * .6:
            continue
        if label[1] in out:
            duplicates.add(label[1])
        out[label[1]] = _candidate(label[1], unit, [first[0], second[0]], amounts,
                                   min(c[5] for c in [*header[:3], units[0], row[0]]))
    return [row for label, row in out.items() if label not in duplicates]


@lru_cache(maxsize=1)
def _engine():
    import rapidocr

    root = Path(rapidocr.__file__).parent / 'models'
    models = {'Det': 'PP-OCRv6_det_small.onnx', 'Rec': 'PP-OCRv6_rec_small.onnx',
              'Cls': 'ch_ppocr_mobile_v2.0_cls_mobile.onnx'}
    paths = {f'{stage}.model_path': str(root / name) for stage, name in models.items()}
    if not all(Path(path).is_file() for path in paths.values()):
        raise RuntimeError('Missing bundled RapidOCR model files')
    return rapidocr.RapidOCR(params={'EngineConfig.onnxruntime.intra_op_num_threads': 2,
                                     'EngineConfig.onnxruntime.inter_op_num_threads': 1,
                                     'Global.log_level': 'warning', **paths})


def _page_cells(output):
    if output.boxes is None or output.txts is None or output.scores is None:
        return []
    return [(text[:1600], float(min(box[:, 0])), float(min(box[:, 1])), float(max(box[:, 0])),
             float(max(box[:, 1])), float(score))
            for box, text, score in zip(output.boxes[:1600], output.txts, output.scores)]


def scan_pages(data, pages):
    indexes = list(pages)[:SCAN_LIMIT]
    if not indexes or not SCAN_LOCK.acquire(timeout=5):
        return []
    results = []
    try:
        engine = _engine()
        for index in indexes:
            try:
                cells = _page_cells(engine(render_page(data, index)))
                if cells:
                    text = '\n'.join(' '.join(c[0] for c in row) for row in _bands(cells))
                    results.append({'id': f'p{index}', 'page': index, 'method': 'ocr',
                                    'section': '本地 OCR · 待对照原页', 'text': text[:10000],
                                    'candidates': table_candidates(cells)})
            except Exception as error:
                LOG.warning('OCR page %s failed (%s)', index, type(error).__name__)
    except Exception as error:
        LOG.warning('Local OCR initialization failed (%s)', type(error).__name__)
    finally:
        SCAN_LOCK.release()
    return results
