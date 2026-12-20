"""Conservative local screening of annual-report key-indicator tables.

Automatic screening never grants human confirmation to the editable ledger.
"""

import hashlib
import json
import re
from decimal import InvalidOperation, ROUND_HALF_UP

from app.core import UNITS, number

VERSION = "annual-table-v5"
TARGETS = (("revenue", "营业收入"), ("profit", "归属于上市公司股东的净利润"),
           ("cashflow", "经营活动产生的现金流量净额"))
DISCLAIMER = "本地自动初筛，未经人工确认；仅检查已识别主要指标表的披露同比，不代表全文陈述已核查，不构成审计意见或投资建议。"
# Two decimal places make wrapped monetary cells separable without guessing columns.
CELL = re.compile(r"[-+]?(?:\d{1,3}(?:,\d{3})+|\d+)\.\d{2}[%％]?")
SH_HEADER = re.compile(r"主要会计数据和财务指标[（(]一[）)]主要会计数据"
                       r"单位[:：](亿元|万元|元)[.。;；]?币种[:：]人民币(?:主要财务指标)?主要会计数据"
                       r"(20\d{2})年(20\d{2})年本期比上年同期增减[（(][%％][）)](20\d{2})年")
SH_COLUMNS = {"": (4, 1, 2), "调整后调整前": (5, 1, 3),
              "调整后调整前调整后调整前": (6, 1, 3)}
AMOUNT = r"(?:[-+−]\s*)?(?:\d{1,3}(?:,\d{3})+|\d+)\.\d{2}"
PERCENT = rf"(?:{AMOUNT}[%％]?|不适用)"
SH_END = re.compile(r"20\d{2}年末|[（(]二[）)]主要财务指标|主要会计数据和财务指标")
BJ_HEADER = re.compile(r"(20\d{2})\s*年\s*(20\d{2})\s*年\s*本年比上年增减[%％]?\s*(20\d{2})\s*年")
SZ_END = re.compile(r"20\d{2}年末|基本每股收益|[一二三四五六七八九十]+、")


def fingerprint(report):
    payload = [(e["id"], e["page"], e["text"]) for e in report.get("evidence", [])]
    return hashlib.sha256(json.dumps(payload, ensure_ascii=False).encode()).hexdigest()


def compact_with_positions(text):
    positions = [index for index, char in enumerate(text) if not char.isspace()]
    return "".join(text[index] for index in positions), positions


def empty_item(key, label, reason="未识别到支持的主要指标表；未推断或填零。"):
    return {"id": key, "label": label, "status": "insufficient", "reason": reason,
            "current": None, "previous": None, "unit": None, "stated_growth": None,
            "actual_growth": None, "formula": "—", "quote": "", "evidence_id": None,
            "page": None, "period": None, "previous_period": None, "baseline": None,
            "scope": "主要会计数据表披露口径（自动识别，未人工确认）"}


def calculate(item, current_cell, previous_cell, growth_cell):
    try:
        def numeric(cell):
            return number(re.sub(r"\s+", "", cell).replace("−", "-"))

        current, previous = map(numeric, (current_cell, previous_cell))
        stated = None if growth_cell == "不适用" else numeric(growth_cell.rstrip("%％"))
        item.update(current=str(current), previous=str(previous), stated_growth=None if stated is None else str(stated))
        if stated is None:
            item["disclosed_not_applicable"] = True
        if previous <= 0:
            item["reason"] = "基期为零或负数，不使用普通同比公式；已提取金额，但同比不作判断。"
        elif stated is None:
            item["reason"] = "年报将同比列标为不适用；保留两期金额，不作同比判断。"
        else:
            actual = (current - previous) / previous * 100
            rounded = str(actual.quantize(number("0.01"), rounding=ROUND_HALF_UP))
            item.update(actual_growth=rounded, formula=f"({current} − {previous}) ÷ {previous} × 100% = {rounded}%",
                        status="consistent" if abs(actual - stated) <= number("0.05") else "mismatch")
            item["reason"] = ("自动复算与表内披露同比在0.05个百分点容差内一致。" if item["status"] == "consistent"
                              else "自动复算与表内披露同比不同；请回查原件，不据此认定财务异常。")
    except (InvalidOperation, ValueError, TypeError):
        item["reason"] = "数值格式超出可计算范围，未产生判断。"
    return item


def extract_item(text, positions, evidence, year, header, adjusted, key, label):
    item = empty_item(key, label, "该指标行缺失或版式暂不支持，未推断或填零。")
    match = re.search(re.escape(label) + r"(?:[（(]([^）)]*)[）)])?", text[header:])
    if not match:
        return item
    start, end = header + match.start(), header + match.end()
    tail = text[end:]
    boundary = re.search(r"不适用|[\u4e00-\u9fff]", tail)
    if boundary and boundary.group() == "不适用":
        following = re.search(r"[\u4e00-\u9fff]", tail[boundary.end():])
        body_end = end + (boundary.end() + following.start() if following else len(tail))
    else:
        body_end = end + (boundary.start() if boundary else len(tail))
    body = text[end:body_end]
    item.update(quote=evidence["text"][positions[start]:positions[body_end - 1] + 1],
                evidence_id=evidence["id"], page=evidence["page"], period=f"{year}年度",
                previous_period=f"{year - 1}年度", baseline="调整后" if adjusted else "表内比较期")
    unit = match.group(1)
    if unit not in UNITS:
        item["reason"] = "指标行未明确人民币元/万元/亿元，或币种不支持；不猜测单位。"
        return item
    item["unit"] = unit
    tokens = list(CELL.finditer(body))
    expected_count = 6 if adjusted else 4
    pct_index = 3 if adjusted else 2
    remainder = CELL.sub("", body)
    # Keep the growth placeholder separate from a following positive amount.
    money = r"[-+]?(?:\d{1,3}(?:,\d{3})+|\d+)\.\d{2}"
    explicit = re.fullmatch(
        rf"({money})" * pct_index + r"(-|—|–|－|不适用)" + rf"({money})" * (expected_count - pct_index - 1), body)
    if explicit:
        placeholder = pct_index + 1
        i = end + explicit.end(placeholder)
        gap = evidence["text"][positions[i - 1] + 1:positions[i]]
        if explicit[placeholder] != "-" or re.fullmatch(r"[ \t]+", gap):
            return calculate(item, explicit[1], explicit[3 if adjusted else 2], "不适用")
    if len(tokens) == expected_count - 1 and all(
            not token.group().endswith(("%", "％")) for token in tokens):
        left, right = tokens[pct_index - 1].end(), tokens[pct_index].start()
        gap = body[left:right]
        if gap == remainder:
            prev = tokens[2 if adjusted else 1].group()
            raw_gap = evidence["text"][positions[end + left - 1] + 1:positions[end + right]]
            if not gap and adjusted and prev.startswith("-") and re.search(r"\n[ \t\r]*\n", raw_gap):
                return calculate(item, tokens[0].group(), prev, "不适用")
    if len(tokens) != expected_count or remainder or any(
            token.group().endswith(("%", "％")) != (index == pct_index)
            for index, token in enumerate(tokens)):
        item["reason"] = "金额列、增幅列或小数精度不符合支持的表结构；保留原文，不猜测列归属。"
        return item
    return calculate(item, tokens[0].group(), tokens[2 if adjusted else 1].group(), tokens[pct_index].group())


def shanghai_rows(report, targets):
    """Yield candidates from the explicit RMB key-data table and its immediate continuation."""
    pages = report.get("evidence", [])
    for i, evidence in enumerate(pages):
        text, pos = compact_with_positions(evidence["text"])
        header = SH_HEADER.search(text)
        if not header:
            continue
        unit, year, previous, third = header.groups()
        year = int(year)
        if (int(previous), int(third)) != (year - 1, year - 2):
            continue
        columns = re.match(r"(?:调整后|调整前)*", text[header.end():]).group()
        if columns not in SH_COLUMNS:
            continue
        start = header.end() + len(columns)
        width, baseline_index, growth_index = SH_COLUMNS[columns]
        # Ignore a punctuation typo only in the unused third-year adjusted amount, never in a used cell.
        patterns = [AMOUNT] * width
        patterns[growth_index] = PERCENT
        if width == 6:
            patterns[-2] = rf"(?:{AMOUNT}|\d{{1,3}}(?:,\d{{3}})+\.\d{{3}}\.\d{{2}})"
        cells = re.compile(r"\s*" + r"\s+".join(f"({p})" for p in patterns) + r"(?=\s|$)")
        stop = SH_END.search(text, start)
        first = (evidence, text[:stop.start()] if stop else text, pos, start)
        following = None
        if not stop and i + 1 < len(pages) and pages[i + 1]["page"] == evidence["page"] + 1:
            nxt = pages[i + 1]
            nxt_text, nxt_pos = compact_with_positions(nxt["text"])
            printed = re.match(rf"[^\n]{{0,85}}{year}\s*年年度报告\s*\n\s*{nxt['page']}\s*/\s*\d+\s*\n",
                               nxt["text"].lstrip())
            if printed:
                raw_start = len(nxt["text"]) - len(nxt["text"].lstrip()) + printed.end()
                offset = len(compact_with_positions(nxt["text"][:raw_start])[0])
                nxt_stop = SH_END.search(nxt_text, offset)
                following = (nxt, nxt_text[:nxt_stop.start()] if nxt_stop else nxt_text, nxt_pos, offset)

        revenue_source = first if first[1].startswith("营业收入", start) else following
        if not revenue_source or not (revenue_source is first or (start == len(first[1]) and
                following[1].startswith("营业收入", following[3]))):
            continue

        def parse_row(key, label, source, begin, end, continuation=None):
            e, compact, locations, _ = source
            raw_end = locations[len(compact) - 1] + 1
            tail = e["text"][locations[end - 1] + 1:raw_end]
            match = cells.match(tail)
            remainder = tail[match.end():].lstrip() if match else ""
            if not match or (remainder and not re.match(r"[\u4e00-\u9fff]", remainder)):
                return None
            item = empty_item(key, label)
            item.update(unit=unit, page=e["page"], evidence_id=e["id"],
                        quote=e["text"][locations[begin]:locations[end - 1] + 1 + match.end()],
                        period=f"{year}年度", previous_period=f"{year - 1}年度",
                        baseline="调整后" if columns else "表内比较期")
            if continuation:
                n, _, nloc, nstart = following
                item.update(continuation_page=n["page"], continuation_evidence_id=n["id"],
                            continuation_quote=n["text"][nloc[nstart]:nloc[nstart + len(continuation) - 1] + 1])
            return calculate(item, match[1], match[baseline_index + 1], match[growth_index + 1])

        result = {}
        for key, label in targets:
            matches = []
            for source in (first, following):
                if not source:
                    continue
                e, compact, locations, offset = source
                if key == "revenue":
                    if source is revenue_source:
                        item = parse_row(key, label, source, offset, offset + len(label))
                        if item:
                            matches.append(item)
                    continue
                for loc in re.finditer(re.escape(label), compact[offset:]):
                    begin = offset + loc.start()
                    raw = locations[begin]
                    if begin != offset and e["text"][e["text"].rfind("\n", 0, raw) + 1:raw].strip():
                        continue
                    item = parse_row(key, label, source, begin, offset + loc.end())
                    if item:
                        matches.append(item)
            # A PDF may emit the amounts before the remainder of a label on the next page.
            if following and not stop and key != "revenue":
                for cut in range(2, len(label) - 1):
                    prefix, suffix = label[:cut], label[cut:]
                    if not following[1].startswith(suffix, following[3]):
                        continue
                    begin = text.rfind(prefix, start)
                    if begin < 0 or not cells.fullmatch(evidence["text"][pos[begin + cut - 1] + 1:].rstrip()):
                        continue
                    raw = pos[begin]
                    if evidence["text"][evidence["text"].rfind("\n", 0, raw) + 1:raw].strip():
                        continue
                    item = parse_row(key, label, first, begin, begin + cut, suffix)
                    if item:
                        matches.append(item)
            result[key] = matches or [empty_item(key, label, "该指标行缺失或版式暂不支持，未推断或填零。")]
        yield result


def beijing_rows(report, targets):
    """Read explicit unit-labelled consecutive-year figures in Beijing annual reports."""
    cells = re.compile(rf"\s*({AMOUNT})\s+({AMOUNT})\s+({AMOUNT}[%％]|不适用|[-—–－])\s+({AMOUNT})(?=\s|$)")
    omitted = re.compile(rf"\s*({AMOUNT})\s+({AMOUNT})\s+({AMOUNT})\s*")
    pages = report.get("evidence", [])
    for index, evidence in enumerate(pages):
        raw = evidence["text"]
        text, positions = compact_with_positions(raw)
        sections = list(re.finditer(r"(?:一、盈利能力|二、营运情况)单位[:：](亿元|万元|元)(?![/／])", text))
        for section in sections:
            limit = re.search(r"(?:二、营运情况|三、|四、|五、)", text[section.end():])
            end = section.end() + limit.start() if limit else len(text)
            yield from _beijing_section(pages, index, raw, text, positions, section, end, targets, cells, omitted)


def _beijing_section(pages, index, raw, text, positions, section, end, targets, cells, omitted):
    evidence = pages[index]
    for header in BJ_HEADER.finditer(text, section.end(), min(section.end() + 750, end)):
        year, previous, third = map(int, header.groups())
        if (previous, third) != (year - 1, year - 2):
            continue
        start = header.end()
        part = text[start:end]
        if "单位" in text[section.end():start] or any(t in text[section.end():start] for t in ("调整后", "币种", "美元", "外币")):
            continue
        result = {}
        for key, label in targets:
            for row in re.finditer(re.escape(label), part):
                real_start = positions[start + row.start()]
                if raw[raw.rfind("\n", 0, real_start) + 1:real_start].strip():
                    continue
                tail_start = positions[start + row.end() - 1] + 1
                tail = raw[tail_start:positions[end - 1] + 1]
                match = cells.match(tail)
                if not match or not re.match(r"(?:[ \t]*\r?\n|\s*$)", tail[match.end():]):
                    continue
                item = empty_item(key, label)
                item.update(unit=section[1], page=evidence["page"], evidence_id=evidence["id"],
                            quote=raw[real_start:tail_start + match.end()], period=f"{year}年度",
                            previous_period=f"{previous}年度", baseline="表内比较期")
                growth = match[3] if match[3].endswith(("%", "％")) else "不适用"
                result.setdefault(key, []).append(calculate(item, match[1], match[2], growth))
            if (key != "cashflow" or result.get(key) or end != len(text) or index + 1 >= len(pages)):
                continue
            nxt = pages[index + 1]
            if nxt["page"] != evidence["page"] + 1:
                continue
            cont = re.match(rf"\s*{nxt['page']}\s*/\s*\d+\s*\r?\n\s*额[ \t]*\r?\n", nxt["text"])
            if not cont:
                continue
            cut = part.rfind(label[:-1])
            if cut < 0:
                continue
            begin = positions[start + cut]
            if raw[raw.rfind("\n", 0, begin) + 1:begin].strip():
                continue
            tail = raw[positions[start + cut + len(label) - 2] + 1:]
            match = cells.fullmatch(tail.rstrip())
            blank = omitted.fullmatch(tail) if not match else None
            if not match and not blank:
                continue
            item = empty_item(key, label)
            item.update(unit=section[1], page=evidence["page"], evidence_id=evidence["id"], quote=raw[begin:].strip(),
                        period=f"{year}年度", previous_period=f"{previous}年度", baseline="表内比较期",
                        continuation_page=nxt["page"], continuation_evidence_id=nxt["id"], continuation_quote=cont[0].strip())
            if match:
                growth = match[3] if match[3].endswith(("%", "％")) else "不适用"
                result[key] = [calculate(item, match[1], match[2], growth)]
            else:
                item = calculate(item, blank[1], blank[2], "不适用")
                item["reason"] = "年报同比列为空；保留两期金额，不作同比判断。"
                result[key] = [item]
        if result:
            yield result


def analyze_automatically(report):
    candidates = {key: [] for key, _ in TARGETS}
    table_count = 0
    for rows in shanghai_rows(report, TARGETS):
        table_count += 1
        for key, items in rows.items():
            candidates[key].extend(items)
    for rows in beijing_rows(report, TARGETS):
        table_count += 1
        for key, items in rows.items():
            candidates[key].extend(items)
    pages = report.get("evidence", [])
    for index, evidence in enumerate(pages):
        text, positions = compact_with_positions(evidence["text"])
        heading = re.search("主要会计数据和财务指标", text)
        if not heading:
            continue
        header = re.search(r"(20\d{2})年(20\d{2})年本年比上年增减(20\d{2})年", text[heading.end():])
        if not header:
            continue
        years = list(map(int, header.groups()))
        if years != [years[0], years[0] - 1, years[0] - 2]:
            continue
        header_end = heading.end() + header.end()
        row_start = text.find("营业收入", header_end)
        if row_start < 0:
            continue
        between = text[header_end:row_start]
        adjusted = between == "调整前调整后调整后调整前调整后"
        if between and not adjusted:
            continue
        if "美元" in text[heading.end():header_end] or "外币" in text[heading.end():header_end]:
            continue
        table_count += 1
        stop = SZ_END.search(text, row_start)
        data = text[:stop.start()] if stop else text
        continuation = None
        if not stop and report.get("source_type") == "pdf" and index + 1 < len(pages):
            nxt = pages[index + 1]
            year, page = years[0], nxt["page"]
            printed = re.match(rf"[^\n]{{0,85}}{year}\s*年年度报告(?:全文)?\s*\n\s*{page}\s*\n",
                               nxt["text"].lstrip())
            if printed and page == evidence["page"] + 1:
                more, more_pos = compact_with_positions(nxt["text"])
                offset = len(compact_with_positions(nxt["text"].lstrip()[:printed.end()])[0])
                if more[offset:].startswith(("（元）", "(元)")) and data.endswith(tuple("0123456789")):
                    offset += 3
                limit = SZ_END.search(more, offset)
                continuation = (more[:limit.start()] if limit else more, more_pos, nxt, offset)
        for key, label in TARGETS:
            item = extract_item(data, positions, evidence, years[0], header_end, adjusted, key, label)
            if continuation and item["evidence_id"] is None and continuation[0].startswith(label, continuation[3]):
                more, more_pos, nxt, offset = continuation
                item = extract_item(more, more_pos, nxt, years[0], offset, adjusted, key, label)
            candidates[key].append(item)
    items = []
    for key, label in TARGETS:
        rows = candidates[key]
        if not rows:
            items.append(empty_item(key, label))
            continue
        signatures = {(r["current"], r["previous"], r["unit"], r["stated_growth"], r["period"]) for r in rows}
        if len(signatures) > 1:
            item = empty_item(key, label, "发现多份互相冲突的主要指标表，不自动选择其中一份。")
            item["candidate_pages"] = [r["page"] for r in rows]
            items.append(item)
        else:
            items.append(rows[0])
    extracted = sum(item["current"] is not None for item in items)
    decided = sum(item["status"] in ("consistent", "mismatch") for item in items)
    return {"version": VERSION, "status": "complete" if decided == 3 else "partial" if extracted else "unsupported",
            "items": items, "extracted_count": extracted, "decided_count": decided,
            "mismatch_count": sum(item["status"] == "mismatch" for item in items),
            "table_count": table_count, "human_confirmed": False, "whole_document_checked": False,
            "source_fingerprint": fingerprint(report), "notice": DISCLAIMER}
