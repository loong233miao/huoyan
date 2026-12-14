"""Report profile: identity, audit opinion, chapter map and a few standard A-share disclosures.

Every value keeps its source page and quote. Conflicting candidates are dropped, never guessed.
"""

import re

from app.automatic import compact_with_positions

VERSION = "report-profile-v4"
CN = "一二三四五六七八九十"
CHAPTER = re.compile(r"第([一二三四五六七八九十]{1,3})节()")
KNOWN_TITLES = ("重要提示、目录和释义", "公司简介和主要财务指标", "管理层讨论与分析", "公司治理、环境和社会", "公司治理",
                "环境和社会责任", "重要事项", "股份变动及股东情况", "优先股相关情况", "债券相关情况", "财务报告")
DISCLOSURES = (
    ("top5_customers", "前五名客户销售占比", r"前五名客户合计销售金额占年度销售总额比例(\d{1,3}(?:\.\d+)?)%", "%",
     "客户集中度：比例越高，对少数客户的依赖越大。"),
    ("top5_suppliers", "前五名供应商采购占比", r"前五名供应商合计采购金额占年度采购总额比例(\d{1,3}(?:\.\d+)?)%", "%",
     "供应集中度：关注关键物料的替代来源。"),
    ("rd_ratio", "研发投入占营业收入比例", r"研发投入(?:金额)?占营业收入比例(\d{1,3}(?:\.\d+)?)%", "%",
     "研发强度：口径为研发投入（可能含资本化），与利润表研发费用不同。"),
    ("employees", "期末在职员工总数", r"报告期末在职员工的数量合计[（(]人[)）](\d{1,3}(?:,\d{3})+|\d+)", "人",
     "人员规模：可与收入结合观察人均产出。"),
)
AUDIT = re.compile(r"审计意见类型(标准的无保留意见|带强调事项段的无保留意见|带持续经营重大不确定性段落的无保留意见|无保留意见|保留意见|否定意见|无法表示意见)")
AUDIT_NOTICE = re.compile(r"会计师事务所[^。；]{0,110}?出具了(标准的?无保留意见|包含与持续经营相关的重大不确定性段落的无保留意见|带强调事项段的无保留意见|无保留意见|保留意见|否定意见|无法表示意见)(?:的)?审计报告")
IDENTITY_LABEL = re.compile(r"(?:证券|股票)简称[:：]?([\u4e00-\u9fffA-Za-z*]{2,12})(?:[；;][\u4e00-\u9fffA-Za-z*]{1,12})?(?:股票|证券)代码[:：]?([036489]\d{5})(?!\d)")
IDENTITY_TABLE = re.compile(r"股票简称股票代码(?:变更前股票简称)?A股(?:上海|深圳|北京)证券交易所([\u4e00-\u9fffA-Za-z*]{2,12})([036489]\d{5})(?!\d)")
IDENTITY_REVERSED = re.compile(r"(?:证券|股票)代码[:：]?([036489]\d{5})(?:证券|股票)简称[:：]?([\u4e00-\u9fffA-Za-z*]{2,12}?)(?=公告编号|$)")
IDENTITY_FIELDS = ("股票代码", "证券代码", "股票简称", "证券简称", "变更前", "交易所")
INDUSTRY = re.compile(r"(?:本公司|公司)(?:所属的?行业|所处行业)(?:分类)?(?:为|是|[:：])([^，。；、\n]{2,38})")
BUSINESS = re.compile(r"(?:本公司|公司)(?:的)?(?:主营|主要)业务(?:为|是|包括|[:：])([^。；]{6,230})")
COMPETITION = re.compile(r"(?m)^[ \t]*(?:[一二三四五六七八九十\d]+[、.．][ \t]*)?核心竞争力分析[ \t]*\n[ \t]*([^。；]{12,260})。")


def _hit(e, text, positions, match, group=1):
    start, end = match.start(), match.end()
    begin = positions[max(0, start - 8)]
    finish = positions[min(len(positions) - 1, end + 6)] + 1
    return {"value": match.group(group), "page": e["page"], "evidence_id": e["id"],
            "quote": " ".join(e["text"][begin:finish].split())}


def _unique(hits):
    # Only accept a value if every occurrence agrees; otherwise refuse to choose.
    return hits[0] if hits and len({h["value"] for h in hits}) == 1 else None


def chapters(report):
    found = {}
    for e in report.get("evidence", []):
        text, _ = compact_with_positions(e["text"])
        matches = list(CHAPTER.finditer(text))
        # A table of contents lists many chapters on one page; real headings appear one at a time.
        if len(matches) != 1 or "目录" in text[:40]:
            continue
        m = matches[0]
        title = next((t for t in KNOWN_TITLES if text[m.start(2):].startswith(t)), None)
        if m.start() > 200 or not title or m.group(1) in found:
            continue
        found[m.group(1)] = {"no": m.group(1), "title": title, "page": e["page"], "evidence_id": e["id"]}
    # Keep chapters only while pages increase, so a stray reference never jumps backwards.
    result = []
    for c in sorted(found.values(), key=lambda c: _number(c["no"])):
        if not result or c["page"] > result[-1]["page"]:
            result.append(c)
    return result


def _number(no):
    if no == "十":
        return 10
    if no.startswith("十"):
        return 10 + CN.index(no[1]) + 1
    if no.endswith("十"):
        return (CN.index(no[0]) + 1) * 10
    return CN.index(no) + 1


def company_brief(report, evidence):
    fields = {"industry": [], "business": [], "competition": []}
    for e in evidence:
        text = e["text"]
        compact, _ = compact_with_positions(text)
        if "目录" in compact[:100] or not text.strip():
            continue
        for field, pattern in (("industry", INDUSTRY), ("business", BUSINESS), ("competition", COMPETITION)):
            for match in pattern.finditer(text):
                value = re.sub(r"(?<=[\u4e00-\u9fff])\s+(?=[\u4e00-\u9fff])", "", match[1])
                value = " ".join(value.split()).strip(" ，、：。")
                if not value or "不适用" in value or not re.search(r"[\u4e00-\u9fff]", value):
                    continue
                fields[field].append({"value": value, "quote": " ".join(match[0].split()),
                                      "page": e["page"], "evidence_id": e["id"], "report_id": report.get("id")})
    return {key: hit for key, hits in fields.items() if (hit := _unique(hits) if key == "industry" else next(iter(hits), None))}


def profile(report):
    evidence = [e for e in report.get("evidence", []) if e.get("method") != "ocr"]
    codes, names, audits, standalone_codes = [], [], [], []
    found = {key: [] for key, *_ in DISCLOSURES}
    for e in evidence:
        text, positions = compact_with_positions(e["text"])
        if not text:
            continue
        if e["page"] <= 20:
            for pattern, name_group, code_group in ((IDENTITY_LABEL, 1, 2), (IDENTITY_TABLE, 1, 2), (IDENTITY_REVERSED, 2, 1)):
                for match in pattern.finditer(text):
                    if not any(field in match[name_group] for field in IDENTITY_FIELDS):
                        names.append(_hit(e, text, positions, match, name_group))
                        codes.append(_hit(e, text, positions, match, code_group))
            standalone_codes.extend(_hit(e, text, positions, m) for m in re.finditer(r"(?:证券|股票)代码[:：]?([036489]\d{5})(?!\d)", text))
        audits += [_hit(e, text, positions, m) for m in AUDIT.finditer(text)]
        if e["page"] <= 8 and "重要提示" in text[:300]:
            for match in AUDIT_NOTICE.finditer(text):
                hit = _hit(e, text, positions, match)
                hit["value"] = {"标准无保留意见": "标准的无保留意见",
                                "包含与持续经营相关的重大不确定性段落的无保留意见": "带持续经营重大不确定性段落的无保留意见"}.get(hit["value"], hit["value"])
                audits.append(hit)
        for key, label, pattern, unit, note in DISCLOSURES:
            found[key] += [_hit(e, text, positions, m) for m in re.finditer(pattern, text)]
    disclosures = []
    for key, label, pattern, unit, note in DISCLOSURES:
        hit = _unique(found[key])
        if hit:
            raw = hit["value"]
            disclosures.append(dict(hit, id=key, label=label, unit=unit, note=note, raw=raw,
                                    value=raw.replace(",", "")))
    year = re.search(r"(20\d{2})\s*年(?:年度)?(?:度)?报告", report.get("name", ""))
    if not year:
        first = compact_with_positions(evidence[0]["text"])[0] if evidence else ""
        year = re.search(r"(20\d{2})年(?:年度|度)报告", first)
    return {"version": VERSION, "code": _unique(codes or standalone_codes), "short_name": _unique(names),
            "year": {"value": year.group(1)} if year else None, "audit": _unique(audits),
            "company_brief": company_brief(report, evidence) if not report.get("synthetic") else {},
            "chapters": chapters(report), "disclosures": disclosures,
            "notice": "公司身份、审计意见与披露比例由本地规则从原文定位，冲突时不选值；未经人工确认。"}
