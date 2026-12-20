"""Evidence-linked analysis of supported Chinese interim filings."""

import re
from decimal import Decimal, InvalidOperation

from app.automatic import AMOUNT, compact_with_positions
from app.core import UNITS
from app.profile import IDENTITY_LABEL, IDENTITY_REVERSED, IDENTITY_TABLE, profile

VERSION = "interim-v11"
TITLES = {"一": 1, "二": 2, "三": 3, "四": 4}
LABELS = {"revenue": "营业收入", "profit": "归母净利润", "cashflow": "经营现金流净额",
          "deducted_profit": "扣非归母净利润",
          "cost": "营业成本", "gross_margin": "毛利率", "net_margin": "归母净利率",
          "capex": "资本开支（现金口径）", "free_cashflow": "自由现金流（估算）"}
KEY_ROWS = {"revenue": "营业收入", "profit": "归属于上市公司股东的净利润",
            "deducted_profit": "归属于上市公司股东的扣除非经常性损益的净利润",
            "cashflow": "经营活动产生的现金流量净额"}
EMPTY = r"(?:[-—–－]{1,2}|不适用)"
PERIOD_AMOUNT = r"(?:[-+−]\s*)?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d{1,2})?"
PERIOD_UNITS = UNITS | {"千元": Decimal(1000), "百万元": Decimal(1_000_000)}
UNIT_NAME = "|".join(sorted(PERIOD_UNITS, key=len, reverse=True))
CELL = rf"(?:{PERIOD_AMOUNT}|{EMPTY})"
PCT = rf"(?:{PERIOD_AMOUNT}\s*[%％]|{EMPTY})"
HEADER_PCT = rf"(?:{PERIOD_AMOUNT}(?:\s*[%％])?|{EMPTY})"
PERIOD = re.compile(r"(20\d{2})年?(?:第?([一二三四1234])季度报告|半年度报告|半年报|第?([一二三四1234])季报)")
PCT_HEAD = r"(?:增减(?:变动幅度)?|变动幅度)(?:[（(][%％][）)])?"
HEAD_PAIR = re.compile(rf"本报告期(?:[（(]1[-—–－至]6月[）)])?上年同期本报告期比上年同期{PCT_HEAD}")
HEAD_RESTATED = re.compile(HEAD_PAIR.pattern + r"调整前调整后调整后")
HEAD_YTD = re.compile(rf"本报告期本报告期比上年同期{PCT_HEAD}年初至报告期末年初至报告期末比上年同期{PCT_HEAD}")
STOP = re.compile(r"本报告期末上年度末|基本每股收益|非经常性损益项目|境内外会计准则")
PRODUCT_HEADER = re.compile(r"营业收入营业成本毛利率营业收入比上年同期增减营业成本比上年同期增减毛利率比上年同期增减")
FOREIGN = re.compile(r"币种[:：](?!人民币|CNY|RMB)|(?:单位|金额单位)[:：](?:美元|港币|港元|欧元)", re.I)
SCOPE_CHANGE = re.compile(r"(?:(?<!未)合并(?:报表)?范围(?:发生|存在|有所|有)(?:重大)?(?:变化|变更)|(?:按|采用)新口径.{0,15}重述)")
MERGER_PROFIT = re.compile(rf"本期发生同一控制下企业合并的[^。]{{0,80}}?净利润为[:：]({AMOUNT})元")
STATEMENT_HEAD = re.compile(r"(?m)^[ \t]*(?:[\d一二三四五六七八九十]+[、.．][ \t]*)?(?:(合并|母公司)(年初(?:到|至)报告期末|本报告期)?(利润表|现金流量表|资产负债表|所有者权益变动表)|财务报表附注)[ \t]*(?=\n|$)")
BALANCE_LABELS = {"assets": "资产总计", "liabilities": "负债合计", "money": "货币资金", "receivables": "应收账款", "inventory": "存货", "equity": "归母净资产"}
CAPEX_LABEL = "购建固定资产、无形资产和其他长期资产支付的现金"
REPORT_UNIT = re.compile(rf"单位[:：](?:人民币)?({UNIT_NAME})(?:币种[:：]人民币)?(?=项目|本报告期|审计类型|主要会计数据|$)")
COVER_ID = re.compile(r"(?m)^[ \t]*(?:证券|股票)代码[:：][ \t]*([036489]\d{5})[ \t]+(?:证券|股票)简称[:：][ \t]*([*＊\w·]{2,16})[ \t]*(?=\n|$)")


def text_evidence(report):
    return [e for e in report.get("evidence", []) if e.get("method") != "ocr"]


def period_of(report):
    # A filename alone must not authorize pairing or override the report cover.
    if report.get("synthetic") or (report.get("disclosure") and report["disclosure"].get("kind", "annual") == "annual"):
        return None
    for e in text_evidence(report)[:2]:
        raw = e["text"][:530]
        compact, _ = compact_with_positions(raw)
        if re.search(r"20\d{2}年?(?:年度报告|年报)", compact[:200]):
            return None
        periods = set()
        for line in raw.splitlines()[:14]:
            text, _ = compact_with_positions(line)
            match = PERIOD.search(text)
            if not match or not re.fullmatch(r"(?:全文)?(?:[（(](?:更正|修订|更新)(?:后|版|稿|后全文)?[）)])?", text[match.end():]):
                continue
            prefix = text[:match.start()]
            if prefix and (len(prefix) > 60 or not prefix.endswith(("公司", "集团"))):
                continue
            number = match[2] or match[3]
            periods.add((int(match[1]), TITLES.get(number, int(number) if number and number.isascii() else 2), number is None))
        if len(periods) == 1:
            year, q, half_year = periods.pop()
            return {"year": year, "quarter": q, "half_year": half_year}
        if periods:
            return None
    return None


def dec(cell):
    if cell is None:
        return None
    if isinstance(cell, Decimal):
        return cell if cell.is_finite() else None
    try:
        value = re.sub(r"\s+", "", cell).replace(",", "").replace("−", "-").rstrip("%％")
        if re.fullmatch(r"[（(]\d+(?:\.\d+)?[）)]", value):
            value = "-" + value[1:-1]
        n = Decimal(value)
        return n if n.is_finite() else None
    except (InvalidOperation, TypeError, ValueError):
        return None


def fmt(n):
    if n is None:
        return None
    result = f"{n:.2f}"
    return "0.00" if result == "-0.00" else result


def source(report, e, quote):
    return {"report_id": report.get("id"), "evidence_id": e["id"], "page": e["page"], "quote": quote.strip()[:400]}


def collect(target, key, value, src, yoy=None, previous=None, *, yoy_na=False):
    if value is not None:
        target.setdefault(key, []).append(dict(value=fmt(value), sources=[src], yoy=fmt(yoy), previous=fmt(previous), yoy_na=yoy_na))


def unique(candidates):
    return {k: rows[0] for k, rows in candidates.items() if len({(r["value"], r["previous"], r["yoy"], r.get('yoy_na')) for r in rows}) == 1}


def key_data(report, pages, period):
    direct, cumulative, risky = {}, {}, False
    table_page, style = None, None
    for e in pages[:24]:
        raw = e["text"]
        t, pos = compact_with_positions(raw)
        head = re.search(r"主要(?:会计数据[和及]财务指标|财务数据)", t)
        if head:
            table_page = None
            both, pair = HEAD_YTD.search(t, head.end()), HEAD_PAIR.search(t, head.end())
            restated = HEAD_RESTATED.search(t, head.end()) if period['half_year'] or period['quarter'] == 1 else None
            table = both or restated or pair
            if not table or table.start() - head.end() > 240:
                if re.search(r"[√☑■]是|调整前|调整后", t[head.end():head.end()+140]):
                    risky = True
                dated_key_data(report, e, t, pos, head.end(), period, direct, cumulative)
                continue
            before = t[max(0, head.start()-80):table.start()]
            if FOREIGN.search(before):
                continue
            if restated and not both:
                risky = True
            elif re.search(r"[√☑■]是|调整前|调整后|会计差错更正", t[head.end():table.start()]):
                risky = True
                continue
            unit = REPORT_UNIT.search(t[head.end():table.start()+8])
            unit = unit[1] if unit else None
            pct = HEADER_PCT if unit and re.search(r"[（(][%％][）)]", table[0]) else PCT
            style = (bool(both), bool(restated and not both), unit, pct)
            table_page = e["page"]
            start = table.end()
        elif table_page is not None and e["page"] == table_page + 1 and not FOREIGN.search(t[:100]):
            start = 0
        else:
            continue
        both, restated, unit, pct = style
        end = (stop.start() if (stop := STOP.search(t, start)) else len(t))
        if stop:
            table_page = None
        if end <= start:
            continue
        patterns = (CELL, pct, CELL, pct) if both else (CELL, CELL, CELL, pct) if restated else (CELL, CELL, pct)
        cells = r"\s*" + r"\s+".join(f"({p})" for p in patterns) + r"[ \t\r]*(?=\n|$)"
        for key, label in KEY_ROWS.items():
            for row in re.finditer(re.escape(label) + rf"(?:[（(](?:人民币)?({UNIT_NAME})[）)])?", t[start:end]):
                row_unit = row[1] or unit
                if not row_unit:
                    continue
                left = pos[start + row.start()]
                if raw[raw.rfind("\n", 0, left) + 1:left].strip():
                    continue
                offset = pos[start + row.end() - 1] + 1
                parsed = re.match(cells, raw[offset:pos[end-1]+1])
                if not parsed:
                    continue
                src = source(report, e, raw[left:offset + parsed.end()])
                vals = [dec(cell) for cell in parsed.groups()]
                na = lambda i: re.sub(r'\s+', '', parsed.groups()[i]) == '不适用'
                factor = PERIOD_UNITS[row_unit]
                money = lambda i: vals[i] * factor if vals[i] is not None else None
                if both and period["quarter"] > 1 and not period["half_year"]:
                    collect(direct, key, money(0), src, vals[1], yoy_na=na(1))
                    collect(cumulative, key, money(2), src, vals[3], yoy_na=na(3))
                elif not both and (period["half_year"] or period["quarter"] == 1):
                    # A restated table explicitly compares this period with the adjusted prior column.
                    base_idx = 2 if restated else 1
                    collect(cumulative, key, money(0), src, vals[base_idx + 1], money(base_idx), yoy_na=na(base_idx + 1))
    return unique(direct), unique(cumulative), risky


def dated_key_data(report, e, text, positions, start, period, direct, cumulative):
    """Layout with two dated amount columns and an explicit growth column per period."""
    y, q = period["year"], period["quarter"]
    if q not in (1, 3):
        return
    end_month = q * 3
    compare = r"(?:同比)?变动[（(][%％][）)]"

    def dated_pair(first_month):
        dates = rf"{first_month}[-—–－至]{end_month}月"
        return rf"{y}年{dates}{y-1}年{dates}{compare}"

    header = re.compile((dated_pair(7) if q == 3 else "") + dated_pair(1)).search(text, start)
    if not header or header.start() - start > 140 or FOREIGN.search(text[max(0, start-80):header.start()]):
        return
    if re.search(r"调整前|调整后|重述", text[start:header.start()]):
        return
    raw = e["text"]
    origin = positions[header.end()-1] + 1
    block = re.split(r"基本每股收益|非经常性损益项目", raw[origin:], maxsplit=1)[0]
    pct = rf"(?:{PERIOD_AMOUNT}|[（(]\d+(?:\.\d+)?[）)]|{EMPTY})(?:[%％])?"
    cells = r"\s+".join(rf"({part})" for part in (CELL, CELL, pct) * (2 if q == 3 else 1))
    for key, label in KEY_ROWS.items():
        names = (label, "归属于母公司股东的净利润") if key == "profit" else (label,)
        label_expr = "|".join(r"\s*".join(map(re.escape, name)) for name in names)
        for row in re.finditer(rf"(?m)^[ \t]*(?:{label_expr})\s*[（(]人民币({UNIT_NAME})[）)]\s+{cells}[ \t\r]*$", block):
            src = source(report, e, row[0])
            factor = PERIOD_UNITS[row[1]]
            vals = [dec(cell) for cell in row.groups()[1:]]
            for offset, target in ((0, direct), (3, cumulative)) if q == 3 else ((0, cumulative),):
                value, prior, yoy = vals[offset:offset+3]
                collect(target, key, value * factor if value is not None else None, src, yoy, prior * factor if prior is not None else None,
                        yoy_na=row.groups()[offset+3] == '不适用')


def statement_pairs(report, pages, period, *, cash_review=False):
    """Only read explicit two-column consolidated statements, including adjacent continuations."""
    tables = []
    fields = {"利润表": {"revenue": KEY_ROWS["revenue"], "cost": LABELS["cost"], "profit": "归属于母公司股东的净利润"},
              "现金流量表": {"cashflow": KEY_ROWS["cashflow"], "capex": CAPEX_LABEL},
              "资产负债表": BALANCE_LABELS}
    if cash_review:
        fields = {'现金流量表': {**fields['现金流量表'], 'collections': '销售商品、提供劳务收到的现金',
                              'purchases': '购买商品、接受劳务支付的现金', 'inflow': '经营活动现金流入小计',
                              'outflow': '经营活动现金流出小计', 'rebate': '收到的税费返还'}}
    context = None
    for e in pages:
        raw = e["text"]
        marks = list(STATEMENT_HEAD.finditer(raw))
        for mark, end in zip([None, *marks], [*(m.start() for m in marks), len(raw)]):
            if mark:
                kind = mark[3]
                accepted = mark[1] == "合并" and kind in fields and (
                    not mark[2] if kind == "资产负债表" else
                    mark[2] != "本报告期")
                context = dict(kind=kind, marker=mark[2], page=e["page"], start=e["page"], prefix="", unit=None, rows={}) if accepted else None
                if context:
                    tables.append(context)
            if not context or e["page"] - context["page"] > 1 or e["page"] - context["start"] > 5:
                context = None
                continue
            part = raw[mark.end() if mark else 0:end]
            if not part.strip():
                continue
            context["page"] = e["page"]
            t, _ = compact_with_positions(part)
            if FOREIGN.search(t[:400]):
                if cash_review:
                    context['invalid'] = True
                context = None
                continue
            kind = context["kind"]
            if not context["unit"]:
                context["prefix"] = (context["prefix"] + t)[:500]
                head = context["prefix"]
                unit = REPORT_UNIT.search(head)
                month = period["quarter"] * 3
                day = 30 if month in (6, 9) else 31
                y = period['year']
                snap = rf"{y}年0?{month}月{day}日"
                if cash_review and period['quarter'] == 4:
                    cols = re.search(rf'项目(?:附注)?{y}年度{y-1}年度', head)
                    date_ok = not context['marker']
                elif kind == "资产负债表":
                    cols = re.search(rf"项目(?:期末余额期初余额|期末余额上年年末余额|{snap}{y-1}年12月31日)", head)
                    date_ok = re.search(snap, head)
                else:
                    span = rf"1[—–－至-]0?{month}月"
                    range_col = rf"(?:[（(]{span}[）)]|{span})"
                    quarter_word = {1: "第一季度", 2: "半年度", 3: "前三季度"}.get(period['quarter'])
                    year_cols = rf"{y}年{quarter_word}(?:{range_col})?{y-1}年{quarter_word}(?:{range_col})?" if quarter_word else r"(?!)"
                    cols = re.search(rf"项目(?:本期发生额上期发生额|本期金额上期金额|{year_cols}|{y}年{span}{y-1}年{span})", head)
                    date_ok = context["marker"] or period["half_year"] or period["quarter"] == 1 or re.search(rf"{y}年{span}|{year_cols}", head)
                if not (unit and cols and date_ok) or re.search(r"调整前|调整后|重述", head[:cols.end()]):
                    continue
                context["unit"] = PERIOD_UNITS[unit[1]]
            if cash_review:
                new_unit = REPORT_UNIT.search(t[:400])
                if re.search(r'调整前|调整后|重述', t[:300]) or (new_unit and PERIOD_UNITS[new_unit[1]] != context['unit']):
                    context['invalid'] = True
                if '三、筹资活动产生的现金流量' in part:
                    part = part.split('三、筹资活动产生的现金流量', 1)[0]
                    context['complete'] = True
            for key, label in fields[kind].items():
                words = r"\s*".join(map(re.escape, label))
                if key == 'profit':
                    prefix = r'(?:1[.．、]\s*)?'
                    loss = r'(?:\s*[（(]净亏损以[“"「]?[-−－][”"」]?号填列[）)])?'
                    words = prefix + words + loss
                for row in re.finditer(rf"(?m)^[ \t]*(?:(?:其中|减)[:：][ \t]*)?{words}[ \t]+({PERIOD_AMOUNT})[ \t]+({PERIOD_AMOUNT})[ \t\r]*$", part):
                    c, p = (dec(row[n]) * context["unit"] for n in (1, 2))
                    collect(context["rows"], key, c, source(report, e, row[0]), previous=p)
            if context.get('complete'):
                context = None
    return [(table["kind"], unique(table["rows"])) for table in tables if not table.get('invalid')]


def amount_ties(item, anchor):
    return item and anchor and item["value"] == anchor["value"] and (
        anchor["previous"] is None or item["previous"] == anchor["previous"])


def matches_disclosed_change(value, previous, yoy):
    if yoy is None:
        return True
    base = dec(previous)
    return bool(base) and abs((dec(value) - base) / abs(base) * 100 - dec(yoy)) <= Decimal('0.05')


def balance_anchor(report, pages, key="assets"):
    candidates = {}
    unit = None
    names = ['总资产'] if key == 'assets' else [f'归属于{company}股东的{field}' for company in ('上市公司', '母公司') for field in ('所有者权益', '净资产')]
    label = '(?:' + '|'.join(r'\s*'.join(name) for name in names) + ')'
    for e in pages[:24]:
        raw = e["text"]
        t, pos = compact_with_positions(raw)
        if re.search(r"主要会计数据和财务指标", t) and (marker := REPORT_UNIT.search(t)) and not FOREIGN.search(t[:marker.end()]):
            unit = marker[1]
        head = re.search(rf"本报告期末(?:上年度末|上年末)本报告期末比(?:上年度末|上年末){PCT_HEAD}", t)
        if not head or FOREIGN.search(t[:head.start()]):
            continue
        start = pos[head.end()-1] + 1
        pct = HEADER_PCT if unit and re.search(r"[（(][%％][）)]", head[0]) else PCT
        row = re.search(rf"(?m)^[ \t]*{label}(?:[（(](?:人民币)?({UNIT_NAME})[）)])?\s+({PERIOD_AMOUNT})\s+({PERIOD_AMOUNT})\s+{pct}[ \t\r]*$", raw[start:start + 400])
        if row and (row[1] or unit):
            factor = PERIOD_UNITS[row[1] or unit]
            collect(candidates, key, dec(row[2]) * factor, source(report, e, row[0]), previous=dec(row[3]) * factor)
    return unique(candidates).get(key)


def extract(report):
    period = period_of(report)
    if not period:
        return None
    pages = text_evidence(report)
    direct, cumulative, risky = key_data(report, pages, period)
    assets = balance_anchor(report, pages)
    equity = balance_anchor(report, pages, "equity")
    checks = {"利润表": ("revenue", cumulative.get("revenue")),
              "现金流量表": ("cashflow", cumulative.get("cashflow")),
              "资产负债表": ("assets", assets)}
    fund, balance = {}, {}
    for kind, items in statement_pairs(report, pages, period):
        key, anchor = checks[kind]
        if not amount_ties(items.get(key), anchor):
            continue
        for k, v in items.items():
            (balance if kind == "资产负债表" else fund).setdefault(k, []).append(v)
    for key, value in unique(fund).items():
        if key == 'profit':
            anchor = cumulative.get(key)
            if (not amount_ties(value, anchor) or anchor.get('yoy_na') or
                    not matches_disclosed_change(value['value'], value['previous'], anchor['yoy'])):
                continue
        if key not in ("revenue", "cashflow", "profit") and (key != "capex" or min(dec(value["value"]), dec(value["previous"])) >= 0):
            cumulative[key] = value
        elif key in cumulative and cumulative[key]["previous"] is None:
            cumulative[key] = cumulative[key] | {"previous": value["previous"], "sources": cumulative[key]["sources"] + value["sources"]}
    p = report.get("profile") or profile(report)
    identity = p.get("code") or {}
    short_name = (p.get("short_name") or {}).get("value")
    code = identity.get("value")
    bound = []
    for e in pages[:12]:
        t, _ = compact_with_positions(e["text"])
        if e["page"] > 2 and not re.search(r"公司(?:简介|概况|信息)|基本信息|股票简况", t[:300]):
            continue
        if e["page"] <= 2 and not period["half_year"]:
            t = re.split(r"重要内容提示|重要提示|本公司及董事会", t, maxsplit=1)[0]
        if e["page"] <= 2:
            cover = re.split(r"重要内容提示|重要提示|本公司(?:及董事会|董事会)|主要会计数据", e["text"][:800], maxsplit=1)[0]
            bound.extend(m.groups() for m in COVER_ID.finditer(cover))
        for pattern, ci, ni in ((IDENTITY_LABEL, 2, 1), (IDENTITY_REVERSED, 1, 2), (IDENTITY_TABLE, 2, 1)):
            bound.extend((m[ci], m[ni]) for m in pattern.finditer(t))
    if len(set(bound)) == 1 and (not code or code == bound[0][0]):
        code, short_name = bound[0]
    elif not short_name or (code, short_name) not in bound or len({c for c, _ in bound}) != 1:
        code = None
    for e in pages:
        text = re.sub(r"\s+", "", e["text"])
        if SCOPE_CHANGE.search(text) or any(dec(m[1]) not in (0, None) for m in MERGER_PROFIT.finditer(text)):
            risky = True
            break
    snapshot = unique(balance) if not risky else {}
    if equity:
        snapshot["equity"] = equity
    return period | {"version": VERSION, "code": code,
                     "name": short_name, "risky": risky,
                     "direct": direct, "cumulative": cumulative, "balance": snapshot}


def product_signals(report, revenue=None, include_gains=False, limit=3, *, industries=False):
    rows = []
    active, unit, heading = None, None, None
    pages = text_evidence(report)
    for e in pages:
        if active is not None and e["page"] != active and e["page"] != active + 1:
            active, heading = None, None
        previous_page = active
        if active is not None:
            active = e["page"]
        raw = e["text"]
        t, pos = compact_with_positions(raw)
        blocks = list(PRODUCT_HEADER.finditer(t))
        spans = []
        if active is not None and previous_page is not None:
            spans.append((raw[:pos[blocks[0].start()]] if blocks else raw, unit, heading))
        for h, end in zip(blocks, [*(pos[m.start()] for m in blocks[1:]), len(raw)]):
            before = t[max(0, h.start()-110):h.start()]
            found = re.search(r"单位[:：](亿元|万元|元)(?:币种[:：]人民币)?$", before)
            spans.append((raw[pos[h.end()-1]+1:end], found[1] if found else None, None))
        for span, unit, heading in spans:
            for block in re.split(r"(?m)^[ \t]*(分产品(?:或服务|与服务)?|分行业|分地区|分销售模式|分服务)[ \t]*(?=\n|$)", span):
                if block.startswith("分") and block in ("分产品", "分产品或服务", "分产品与服务", "分行业", "分地区", "分销售模式", "分服务"):
                    heading = block
                    continue
                if not heading or not unit or not (heading == '分行业' if industries else heading.startswith('分产品')):
                    continue
                # Some PDFs split a decimal or product name across extracted lines.
                amount_cell = AMOUNT.replace(r"\.\d{2}", r"\.\s*\d\s*\d")
                name_cell = r"[\u4e00-\u9fffA-Za-z][\u4e00-\u9fffA-Za-z0-9（）()·/、 \t]{0,32}(?:\n[ \t]*[\u4e00-\u9fff（）()A-Za-z]{1,16}){0,2}?"
                for row in re.finditer(rf"(?m)^[ \t]*({name_cell})\s+({amount_cell})\s+({amount_cell})\s+({PCT})\s+({PCT})\s+({PCT})\s+({PCT})[ \t\r]*$", block):
                    name = re.sub(r"\s+", "", row[1])
                    rev, cost, margin, growth, cost_growth, change = map(dec, row.groups()[1:])
                    if name in ("合计", "总计", "小计") or not rev or margin is None or (not include_gains and (change is None or change >= 0)):
                        continue
                    if rev < 0 or cost is None or cost < 0 or abs((rev-cost)/rev*100-margin) > Decimal("0.06"):
                        continue
                    rows.append(dict(source(report, e, row[0]), name=name, revenue=fmt(rev * UNITS[unit]), cost=fmt(cost * UNITS[unit]),
                                     margin=fmt(margin), delta=fmt(change), growth=fmt(growth), cost_growth=fmt(cost_growth)))
        active = e["page"] if blocks and unit else None  # one adjacent-page continuation only
    by_name = {}
    for row in rows:
        by_name.setdefault(row["name"], []).append(row)
    valid = [rs[0] for rs in by_name.values() if len({tuple(r[k] for k in ("revenue", "cost", "margin", "delta", "growth", "cost_growth")) for r in rs}) == 1]
    total = dec(revenue["value"]) if revenue else None
    if include_gains and total and total > 0 and sum(dec(r["revenue"]) for r in valid) <= total:
        for row in valid:
            row.update(share=fmt(dec(row["revenue"]) / total * 100), share_sources=revenue["sources"])
    return sorted(valid, key=lambda r: Decimal(r["revenue"]), reverse=True)[:limit]


def product_contributions(products, revenue, cost):
    """Only attribute change when the disclosed product table covers the consolidated totals."""
    if not products or not revenue or not cost:
        return []
    sales, prev_sales = dec(revenue['value']), dec(revenue.get('previous'))
    spend, prev_spend = dec(cost['value']), dec(cost.get('previous'))
    if not (sales and prev_sales and min(sales, prev_sales) > 0 and spend is not None and prev_spend is not None):
        return []
    if sum(dec(r['revenue']) for r in products) != sales or sum(dec(r['cost']) for r in products) != spend:
        return []
    priors = []
    for r in products:
        growth, cost_growth = dec(r['growth']), dec(r['cost_growth'])
        if growth is None or cost_growth is None or min(growth, cost_growth) <= -100:
            return []
        s = dec(r['revenue']) / (1 + growth / 100)
        c = dec(r['cost']) / (1 + cost_growth / 100)
        if r['delta'] is None or abs((s-c)/s*100 - (dec(r['margin']) - dec(r['delta']))) > Decimal('0.06'):
            return []
        priors.append((s, c))
    # Prior amounts are reconstructed from rounded disclosure percentages.
    if abs(sum(s for s, _ in priors) - prev_sales) > prev_sales * Decimal('0.0005') or (
            abs(sum(c for _, c in priors) - prev_spend) > abs(prev_spend) * Decimal('0.0005')):
        return []
    if (sales - spend) / sales >= (prev_sales - prev_spend) / prev_sales:
        return []
    result = []
    for r, (s, c) in zip(products, priors):
        impact = ((dec(r['revenue']) - dec(r['cost'])) / sales - (s - c) / prev_sales) * 100
        if dec(fmt(impact)) < 0:
            result.append(r | {"impact": fmt(impact), "total_sources": revenue['sources'] + cost['sources']})
    return sorted(result, key=lambda r: dec(r['impact']))[:3]


def margin_checks(rows, cumulative, products, attribution, quarter, risky):
    if risky:
        return []
    out = []
    for scope, records, comparisons, can_attribute in (
        ("单季", rows, (("yoy", "同比", "yoy_previous"), ("qoq", "环比", "prior")), quarter == 1),
        ("半年累计" if quarter == 2 else "前三季度累计" if quarter == 3 else "年初至期末", cumulative,
         (("yoy", "同比", "previous"),), True),
    ):
        if records is cumulative and quarter == 1 and any(c["scope"] == "单季同比" for c in out):
            continue
        row = next((r for r in records if r['key'] == 'gross_margin'), {})
        for comparison, label, baseline in comparisons:
            change = dec(row.get(comparison))
            if change is None or change >= 0:
                continue
            prior = dec(row.get(baseline))
            now = dec(row.get('current', row.get('value')))
            allowed = can_attribute and comparison == 'yoy'
            out.append({"scope": scope + label, "margin": fmt(now), "baseline": fmt(prior), "change": fmt(change),
                        "cost_share": fmt(100 - now), "previous_cost_share": fmt(100 - prior) if prior is not None else None,
                        "contributors": attribution if allowed else [], "partial_products": bool(allowed and products),
                        "sources": row['sources'] + row.get('prior_sources' if comparison == 'qoq' else 'yoy_sources', [])})
    return out


def previous_difference(current, earlier):
    c, p = dec(current.get('previous')), dec(earlier.get('previous'))
    return fmt(c-p) if c is not None and p is not None else None


def growth(value, base):
    v, b = dec(value), dec(base)
    return fmt((v-b)/b*100) if v is not None and b is not None and b > 0 else None


def headline(period):
    direct, cumulative = period['direct'], period['cumulative']
    single = not period['half_year'] and (period['quarter'] == 1 or (
        period['quarter'] > 1 and bool(direct.get('revenue')) and
        (bool(direct.get('profit')) or not cumulative.get('revenue'))))
    facts = direct if single and period['quarter'] > 1 else cumulative

    def yoy(key):
        item = facts.get(key) or {}
        return item.get('yoy') if item.get('yoy') is not None else (
            growth(item.get('value'), item.get('previous')) if not (period['risky'] or item.get('yoy_na')) else None)

    return {'basis': '半年累计' if period['half_year'] else '单季' if single else '年初至期末',
            'revenue': facts.get('revenue', {}).get('value'), 'revenue_yoy': yoy('revenue'), 'profit_yoy': yoy('profit')}


def reading_cards(rows, cumulative, products, risky, quarter):
    groups = [('growth', '收入与利润', ('revenue', 'profit')),
              ('margin', '毛利率与净利率', ('gross_margin', 'net_margin')),
              ('cash', '利润兑现与现金投入', ('cashflow', 'capex', 'free_cashflow'))]
    single, totals = ({r['key']: r for r in table} for table in (rows, cumulative))
    # Analyze each scope separately; a single-quarter card must not explain a cumulative change.
    single_notes = reading_notes(rows, [], products, risky, quarter)
    total_notes = reading_notes([], cumulative, products, risky, quarter)
    out = []
    for ident, title, keys in groups:
        qs = [single[k] | {'scope': '单季'} for k in keys if k in single]
        ys = [totals[k] | {'scope': '单季' if quarter == 1 else '半年累计' if quarter == 2 else '年初至期末',
                           'current': totals[k]['value']} for k in keys if k in totals]
        comparable = lambda records: sum(r.get('qoq') is not None or r.get('yoy') is not None for r in records)
        use_totals = (comparable(ys), len(ys)) > (comparable(qs), len(qs))
        facts = ys if use_totals else qs
        if not facts:
            continue
        scope_notes = total_notes if use_totals else single_notes
        related = [x for x in scope_notes if (
            (ident == 'growth' and x.startswith('营收')) or
            (ident == 'margin' and ('毛利率' in x or '净利率' in x)) or
            (ident == 'cash' and ('现金' in x or '资本开支' in x)))]
        out.append({'id': ident, 'title': title, 'facts': facts, 'notes': related})
    return out


def annual_quarter_amounts(report, year):
    facts = {fact['id']: fact for fact in (report.get('diagnosis') or {}).get('facts', [])
             if fact.get('period') == f'{year}年度' and fact.get('status') == 'consistent' and fact.get('unit') in UNITS}
    header = r'分季度主要财务指标单位[:：](?:人民币)?(亿元|万元|元)(?:项目)?第一季度第二季度第三季度第四季度'
    cells = r'[ \t]+'.join([rf'({AMOUNT})'] * 4)
    pages = text_evidence(report)[:24]
    for index, page in enumerate(pages):
        text, positions = compact_with_positions(page['text'])
        match = re.search(header, text)
        if not match:
            continue
        block = page['text'][positions[match.end() - 1] + 1:][:900]
        for key in ('revenue', 'profit', 'deducted_profit'):
            fact = facts.get(key)
            if not fact or dec(fact.get('current')) is None:
                continue
            label = r'\s*'.join(KEY_ROWS[key])
            matches = [(row, []) for row in re.finditer(rf'(?m)^[ \t]*{label}[ \t]+{cells}[ \t\r]*$', block)]
            if key == 'deducted_profit' and index + 1 < len(pages):
                following = pages[index + 1]
                partial = re.search(rf'(?m)^[ \t]*归属于上市公司股东[ \t]+{cells}\s*\Z', block)
                suffix = re.match(rf'\s*(?:[^\n]{{0,85}}{year}\s*年年度报告(?:全文)?\s*\n\s*[-—]?\s*{following["page"]}\s*[-—]?\s*)?'
                                  r'的扣除非经常性损益\s*的净利润\s*(?=\n|$)', following['text'])
                if partial and following['page'] == page['page'] + 1 and suffix:
                    matches.append((partial, [source(report, following, suffix[0])]))
            for row, extra in matches:
                amounts = tuple(dec(cell) * UNITS[match[1]] for cell in row.groups())
                if sum(amounts) == dec(fact['current']) * UNITS[fact['unit']]:
                    yield key, amounts, [source(report, page, row[0]), *extra]


def supplement_quarter_comparisons(current, rows, totals, annuals):
    if not current['code'] or current['risky'] or current['quarter'] != 3:
        return
    year = current['year'] - 1
    candidates = {}
    for report in annuals:
        profile_data = report.get('profile') or {}
        disclosure = report.get('disclosure') or {}
        if (report.get('synthetic') or report.get('interim') or
                (profile_data.get('code') or {}).get('value') != current['code'] or
                str((profile_data.get('year') or {}).get('value')) != str(year) or
                disclosure.get('code', current['code']) != current['code'] or str(disclosure.get('year', year)) != str(year)):
            continue
        for key, amounts, reference in annual_quarter_amounts(report, year):
            candidates.setdefault(key, {}).setdefault(amounts, reference)
    for row in rows:
        options = candidates.get(row['key'], {})
        if len(options) != 1 or row['yoy_previous'] is not None or row['note'] or row['yoy_basis'] != 'disclosed':
            continue
        amounts, references = next(iter(options.items()))
        cumulative = next((item for item in totals if item['key'] == row['key']), None)
        if not cumulative or cumulative.get('yoy_na') or not matches_disclosed_change(row['current'], amounts[2], row['yoy']):
            continue
        prior_total = sum(amounts[:3])
        if (row['key'] == 'deducted_profit' and cumulative['previous'] is None and cumulative['yoy'] is not None
                and matches_disclosed_change(cumulative['value'], prior_total, cumulative['yoy'])):
            cumulative.update(previous=fmt(prior_total), sources=cumulative['sources'] + references)
        if prior_total == dec(cumulative['previous']):
            row['yoy_previous'] = fmt(amounts[2])
            row['yoy_previous_sources'] = references
            row['yoy_sources'] = references


def missing_trend_bases(view):
    if not view.get('code') or view['risky']:
        return []
    missing = []
    for group, field in (('rows', 'yoy_previous'), ('cumulative', 'previous')):
        for row in view[group]:
            if (row['key'] in KEY_ROWS and row.get(field) is None and row.get('sources')
                    and row.get('yoy_basis') == 'disclosed' and dec(row.get('yoy')) is not None
                    and not row.get('yoy_na') and not row.get('note') and not row.get('derived')):
                missing.append((group, row))
    return missing


def trend_bases(view, prior, *, official=None):
    result = {'status': 'conflict', 'rows': {}, 'cumulative': {}}
    if (not prior or prior.get('risky') or prior.get('code') != view['code'] or prior.get('year') != view['year'] - 1
            or prior.get('quarter') != view['quarter'] or prior.get('half_year') != view['half_year']):
        return result
    for row in view['cumulative']:
        peer = prior['cumulative'].get(row['key'])
        if peer and row.get('previous') is not None and dec(peer['value']) != dec(row['previous']):
            return result
    result['status'] = 'checked'
    for group, row in missing_trend_bases(view):
        scope = 'direct' if group == 'rows' and view['quarter'] > 1 else 'cumulative'
        peer = prior[scope].get(row['key'])
        if not peer or not peer.get('sources'):
            continue
        amount = row['current'] if group == 'rows' else row['value']
        if not matches_disclosed_change(amount, peer['value'], row['yoy']):
            result['status'] = 'conflict'
            continue
        reference = peer['sources'][0]
        if official:
            reference = {'url': official['url'], 'year': prior['year'], 'page': reference['page']}
        result[group][row['key']] = {'value': peer['value'], 'source': reference}
    return result


def assess(report, related, *, annuals=()):
    current = report.get("interim") or extract(report)
    if not current:
        return None
    year, quarter, code = (current[key] for key in ("year", "quarter", "code"))
    periods = {quarter: [current]}
    matching = []
    for other in related:
        if other.get("id") == report.get("id"):
            continue
        s = other.get("interim") or extract(other)
        if s and code and s["code"] == code and s["year"] == year and s["quarter"] < quarter:
            periods.setdefault(s["quarter"], []).append(s)
            matching.append((other, s))

    def choose(q, field, key, compare=True):
        candidates = periods.get(q, [])
        if compare and any(s["risky"] for s in candidates):
            return None
        result = [s[field][key] for s in candidates if key in s[field]]
        if not result or len({r['value'] for r in result}) != 1:
            return None
        if len({r.get('previous') for r in result if r.get('previous') is not None}) > 1:
            return result[0] | {"previous": None}
        return next((r for r in result if r.get('previous') is not None), result[0])

    def quarter_value(q, key):
        direct = choose(q, "direct", key, compare=q != quarter)
        ytd = choose(q, "cumulative", key, compare=q != quarter)
        if q == quarter and current["risky"]:
            return direct or (ytd if q == 1 else None), True
        if q == 1:
            return direct or ytd, False
        earlier = choose(q-1, "cumulative", key)
        if not ytd or not earlier:
            return direct, False
        amount = dec(ytd["value"]) - dec(earlier["value"])
        if direct and dec(direct["value"]) != amount:
            return direct, True
        if key in ("revenue", "cost", "capex") and amount < 0:
            return direct, True
        sources = ytd['sources'] + earlier['sources']
        previous = previous_difference(ytd, earlier)
        if key in ('revenue', 'cost', 'capex') and previous is not None and dec(previous) < 0:
            previous = None
        if direct:
            if direct.get('previous') is not None and direct['previous'] != previous:
                return direct, previous is not None
            if key == 'profit' and previous is not None and not matches_disclosed_change(direct['value'], previous, direct.get('yoy')):
                return direct, True
            return direct | {"previous": direct.get('previous') or previous,
                             "yoy_sources": sources if previous is not None else []}, False
        return {"value": fmt(amount), "previous": previous, "sources": sources, "derived": True}, False

    def period_value(q, key):
        if key == "free_cashflow":
            cash, conflict_a = quarter_value(q, "cashflow")
            capex, conflict_b = quarter_value(q, "capex")
            if conflict_a or conflict_b:
                return None, True
            return free_cashflow(cash, capex), False
        if key not in ("gross_margin", "net_margin"):
            return quarter_value(q, key)
        revenue, conflict_a = quarter_value(q, "revenue")
        base, conflict_b = quarter_value(q, "cost" if key == "gross_margin" else "profit")
        if conflict_a or conflict_b:
            return None, True
        return ratio(key, revenue, base), False

    rows = []
    for key, label in LABELS.items():
        if key == "cost":
            continue
        c, inconsistent = period_value(quarter, key)
        p, prior_inconsistent = period_value(quarter-1, key) if quarter > 1 else (None, False)
        if not c:
            continue
        base = dec(p["value"]) if p else None
        diff = dec(c["value"]) - base if base is not None else None
        margin = key.endswith("margin")
        change = diff if margin else diff / base * 100 if diff is not None and base > 0 else None
        note = ("追溯调整或合并口径变化，暂不比较。" if current["risky"] else
                "直接披露与累计倒算不一致，暂不比较。" if inconsistent or prior_inconsistent else
                "上季基期为零或负数，不计算环比百分比。" if p and change is None else "")
        yoy, yoy_basis = c.get('yoy'), None
        if yoy is not None:
            yoy_basis = 'calculated' if margin else 'disclosed'
        elif not inconsistent and not current['risky'] and not margin and not c.get('yoy_na'):
            yoy = growth(c['value'], c.get('previous'))
            if yoy is not None:
                yoy_basis = 'calculated'
        if yoy_basis == 'calculated' and (inconsistent or current['risky']):
            yoy, yoy_basis = None, None
        rows.append({"key": key, "label": label, "unit": "%" if margin else "元", "current": c["value"],
                     "prior": p["value"] if p else None, "qoq": fmt(change) if not (inconsistent or prior_inconsistent) else None,
                     "yoy": yoy, "yoy_basis": yoy_basis, "yoy_sources": c.get('yoy_sources', []) if yoy_basis else [],
                     "yoy_previous": c.get('previous') if not (current['risky'] or inconsistent or c.get('yoy_na')) else None,
                     "yoy_previous_sources": c.get('yoy_sources', []),
                     "derived": c.get("derived", False), "sources": c["sources"],
                     "prior_sources": p["sources"] if p else [], "note": note,
                     "delta": fmt(diff) if not (inconsistent or prior_inconsistent) else None})
    ytd = []
    cumulative = current["cumulative"]
    for key, label in LABELS.items():
        if key == "cost":
            continue
        if key == "free_cashflow":
            item = free_cashflow(cumulative.get("cashflow"), cumulative.get("capex"))
        elif key.endswith("margin"):
            item = ratio(key, cumulative.get("revenue"), cumulative.get("cost" if key == "gross_margin" else "profit"))
        else:
            item = cumulative.get(key)
        if item:
            yoy = item.get('yoy')
            basis = 'calculated' if key.endswith('margin') else 'disclosed'
            if yoy is None and not key.endswith('margin') and not current['risky'] and not item.get('yoy_na'):
                yoy, basis = growth(item['value'], item.get('previous')), 'calculated'
            ytd.append(item | {"key": key, "label": label, "unit": "%" if key.endswith("margin") else "元",
                               "yoy": None if current['risky'] and basis == 'calculated' else yoy,
                               "yoy_basis": basis})
    supplement_quarter_comparisons(current, rows, ytd, annuals)
    missing = sorted({n for n in (quarter - 1, quarter - 2) if n > 0 and n not in periods})
    products = product_signals(report, cumulative.get("revenue"), include_gains=True, limit=None)
    attribution = [] if current['risky'] else product_contributions(products, cumulative.get('revenue'), cumulative.get('cost'))
    reference = None
    if quarter == 3 and code:
        matches = [(r, i) for r, i in matching if i['quarter'] == 2 and i['half_year'] and not i['risky'] and r.get('evidence')]
        if len(matches) == 1:
            earlier, earlier_interim = matches[0]
            h_products = product_signals(earlier, earlier_interim['cumulative'].get('revenue'), include_gains=True, limit=None)
            if h_products:
                reference = {'period': f'{year} 年半年报', 'products': h_products[:6]}
    balance = current.get("balance", {})
    snapshot = [item | {"key": key, "label": BALANCE_LABELS[key], "unit": "元"} for key, item in balance.items()]
    if item := ratio("leverage", balance.get("assets"), balance.get("liabilities")):
        snapshot.append(item | {"key": "leverage", "label": "资产负债率", "unit": "%"})
    insights = reading_notes(rows, ytd, products, current["risky"], quarter)
    return {"year": year, "quarter": quarter, "half_year": current["half_year"], "rows": rows, "cumulative": ytd,
            "missing": missing, "code": code, "risky": current["risky"], "products": products[:5], "balance": snapshot,
            "product_attribution": attribution, "product_reference": reference,
            "margin_check": margin_checks(rows, ytd, products, attribution, quarter, current['risky']),
            "insights": insights, "reading": reading_cards(rows, ytd, products, current['risky'], quarter),
            "note": "单季回落不等于经营萎缩。环比未做季节调整，也可能受订单交付、基期或合并范围变化影响；需与同口径同比和连续多季一起看。"}


def reading_notes(rows, cumulative, products, risky, quarter):
    insights = []
    metrics = {row["key"]: row for row in rows}
    ytd = {row["key"]: row for row in cumulative}
    revenue, gross, net = (metrics.get(k) or {} for k in ("revenue", "gross_margin", "net_margin"))
    cash, profit = (metrics.get(k) or {} for k in ("cashflow", "profit"))
    if (delta := dec(revenue.get("qoq"))) is not None and delta < 0:
        yoy = dec(revenue.get("yoy"))
        if yoy is not None and yoy > 0:
            insights.append("营收较上季度回落，但仍高于去年同期。一个季度的回落不等于持续收缩。")
        elif yoy is not None and yoy < 0:
            insights.append("单季营收同时低于上季度和上年同期，但还不能据此判定业务持续收缩。")
        else:
            insights.append("营收较上季度回落，不能据一个季度判断业务持续收缩。")
    margin_delta = dec(gross.get("qoq"))
    cumulative_delta = dec(ytd.get("gross_margin", {}).get("yoy")) if not risky else None
    margin_scope = ("单季" if margin_delta is not None and margin_delta < 0 else
                    ("本季度" if quarter == 1 else "累计") if cumulative_delta is not None and cumulative_delta < 0 else None)
    if margin_scope:
        reason = "每百元收入留下的毛利减少；可能与售价、单位成本或产品组合有关，不能单凭毛利率判断竞争力或议价权下降。"
        if not any((dec(r["delta"]) or 0) < 0 for r in products):
            reason += "未识别到足以点名的产品毛利降幅，不做产品归因。"
        insights.append(f"{margin_scope}毛利率下降。{reason}")
    net_delta = dec(net.get('qoq'))
    ytd_net_delta = dec(ytd.get('net_margin', {}).get('yoy')) if not risky else None
    if net_delta is not None and net_delta < 0:
        if margin_delta is not None and margin_delta >= 0:
            gap = fmt(margin_delta - net_delta)
            insights.append(f"毛利率环比没有下降，但每百元收入对应的归母利润少了 {fmt(-net_delta)} 元。"
                            f"两个比率的差额扩大 {gap} 个百分点。变化出现在毛利以下，"
                            "不能仅凭这两个比率分清费用、税负、非经常性损益等项目各自的影响。")
        elif margin_delta is not None and margin_delta < 0:
            insights.append("单季毛利率和归母净利率均回落；前者反映收入与营业成本之间的变化，后者还受到费用、税负等影响，不能用一个原因解释两者。")
        else:
            insights.append("单季归母净利率回落；没有可比的单季毛利率，暂不能区分成本变化、费用或其他因素。")
    elif ytd_net_delta is not None and ytd_net_delta < 0:
        label = "本季度" if quarter == 1 else "累计"
        insights.append(f"{label}归母净利率低于上年同期，每百元收入对应的归母利润减少。")
    cd, pd = dec(cash.get("delta")), dec(profit.get("delta"))
    if cd is not None and pd is not None and cd * pd < 0:
        line = "单季归母利润上升，但经营现金流回落" if pd > 0 else "单季经营现金流改善，但归母利润回落"
        insights.append(f"{line}。这表明本期利润与经营现金流不同步，现有数字不能证实背离原因。")
    if cd is not None and dec(cash.get('prior')) < 0 < dec(cash['current']):
        insights.append("单季经营现金流从净流出转为净流入；负基期不算环比百分比，表中列出金额变化。")
    if dec(profit.get("current")) is not None and dec(cash.get("current")) is not None and dec(profit["current"]) > 0 > dec(cash["current"]):
        insights.append("单季归母利润为正，但经营现金净流出；利润与现金的口径不同，尚不能仅凭这一季判断持续性。")
    if (fcf := metrics.get("free_cashflow")) and dec(fcf["current"]) < 0 and (dec(cash.get("current")) or 0) > 0:
        insights.append("经营活动有现金净流入，但本季度现金口径资本开支更大，估算自由现金流为负；这不等于经营现金流为负。")
    return insights


def ratio(key, revenue, base):
    if not revenue or not base or dec(revenue["value"]) <= 0:
        return None
    r, b = dec(revenue["value"]), dec(base["value"])
    def compute(r, b):
        return (r-b)/r*100 if key == "gross_margin" else b/r*100

    value = compute(r, b)
    pr, pb = dec(revenue.get("previous")), dec(base.get("previous"))
    previous = compute(pr, pb) if pr is not None and pr > 0 and pb is not None else None
    return {"value": fmt(value), "sources": revenue["sources"] + base["sources"],
            "previous": fmt(previous), "yoy": fmt(value-previous) if previous is not None and key != "leverage" else None,
            "yoy_sources": revenue.get('yoy_sources', []) + base.get('yoy_sources', []),
            "derived": bool(revenue.get("derived") or base.get("derived"))}


def free_cashflow(cash, capex):
    if not cash or not capex:
        return None
    return {"value": fmt(dec(cash["value"]) - dec(capex["value"])), "previous": previous_difference(cash, capex),
            "sources": cash["sources"] + capex["sources"],
            "derived": bool(cash.get("derived") or capex.get("derived"))}
