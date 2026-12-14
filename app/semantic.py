"""Bounded full-text retrieval and verbatim disclosure validation; never writes financial facts."""
import hashlib
import json
import re

VERSION = 'semantic-v1'
TOPICS = {
    'growth': ('增长原因', ('营业收入', '收入增长', '净利润', '收入下降')),
    'cash': ('经营现金', ('经营活动产生的现金', '现金流量净额', '回款')),
    'receivables': ('应收与信用', ('应收账款', '信用期', '账龄', '坏账准备')),
    'inventory': ('存货与订单', ('存货', '备货', '在手订单', '跌价准备')),
    'margin': ('产品与成本', ('毛利率', '产品结构', '单位成本', '销售价格', '期间费用')),
    'nonrecurring': ('一次性损益', ('非经常性损益', '政府补助', '资产处置收益')),
    'business': ('业务与研发', ('主营业务', '研发投入', '研发项目', '核心竞争力')),
    'customers': ('客户与供应商', ('前五名客户', '前五大客户', '客户集中', '前五名供应商')),
    'risk': ('经营风险', ('风险因素', '重大风险', '市场竞争', '汇率风险')),
}
POLICY = re.compile(r'会计政策|会计估计|确认和计量|确认与计量|可变现净值|会计准则')
DRIVER = re.compile(r'主要系|主要由于|主要原因|导致|带动|受益|订单|交付|增加|下降|增长|减少|改善|压力')
SPACE = re.compile(r'\s+')


def retrieve(report):
    pages = [e for e in report.get('evidence', []) if e.get('method') != 'ocr']
    digest = hashlib.sha256(json.dumps([VERSION, pages], sort_keys=True, ensure_ascii=True).encode()).hexdigest()
    pools = {k: [] for k in TOPICS}
    for page in pages:
        text = SPACE.sub('', page.get('text') or '')
        if not text or re.match(r'^(?:目录|目次)', text[:8]):
            continue
        for topic, (_, terms) in TOPICS.items():
            matches = list(re.finditer('|'.join(map(re.escape, terms)), text))
            occupied = []
            for match in matches:
                start, end = max(0, match.start() - 100), min(len(text), match.start() + 470)
                if any(abs(start - prior) < 300 for prior in occupied):
                    continue
                excerpt = text[start:end]
                if POLICY.search(excerpt) and not re.search(r'主要系|主要由于|报告期.*(?:增加|下降|增长)', excerpt):
                    continue
                occupied.append(start)
                score = len(set(t for t in terms if t in excerpt)) * 2 + len(DRIVER.findall(excerpt))
                if re.search(r'管理层讨论|经营情况|财务报表附注|变动原因', text[:120]):
                    score += 3
                pools[topic].append((score, page['id'], page.get('page'), start, excerpt))
    sources = []
    for topic, pool in pools.items():
        # Top excerpts per topic, with no more than two from any one page.
        counts = {}
        for score, eid, page, start, excerpt in sorted(pool, key=lambda p: -p[0]):
            if counts.get(eid, 0) >= 2:
                continue
            sources.append({'id': f's{len(sources) + 1}', 'topic': topic, 'title': TOPICS[topic][0],
                            'evidence_id': eid, 'page': page, 'text': excerpt})
            counts[eid] = counts.get(eid, 0) + 1
            if sum(counts.values()) >= 3:
                break
    return {'version': VERSION, 'pages_scanned': len(pages), 'sources': sources,
            'source_digest': digest, 'candidate_count': len(sources),
            'characters_sent': sum(len(s['text']) for s in sources)}


def validate_disclosures(rows, pack, allowed):
    from app.analyst import clean
    from app.llm import NUMBER
    if not isinstance(rows, list):
        return []
    sources = {s['id']: s for s in pack['sources']}
    out, seen, counts = [], set(), {}
    for row in rows[:40]:
        if not isinstance(row, dict):
            continue
        sid, topic, quote = row.get('source_id'), row.get('topic'), row.get('quote')
        if not all(isinstance(v, str) for v in (sid, topic, quote)):
            continue
        source = sources.get(sid)
        if not source or source['topic'] != topic or not 12 <= len(quote) <= 320:
            continue
        # Whitespace is normalized on both sides; the quote must remain a contiguous substring.
        quote = SPACE.sub('', quote)
        if quote not in source['text'] or (topic, quote) in seen or counts.get(topic, 0) >= 2:
            continue
        reading = clean(row.get('reading'), list(allowed) + NUMBER.findall(quote.replace(',', '')), 240)
        if not reading:
            continue
        seen.add((topic, quote))
        counts[topic] = counts.get(topic, 0) + 1
        relation = row.get('relation')
        relation = relation if relation in ('support', 'counter', 'context') else 'context'
        out.append({'topic': topic, 'title': TOPICS[topic][0], 'quote': quote, 'reading': reading,
                    'relation': relation, 'evidence_id': source['evidence_id'], 'page': source['page']})
    return out
