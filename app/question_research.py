"""Select local reading methods and company-specific evidence for a confirmed question."""
import re
from pathlib import Path

from app.investment_context import recent_disclosures
from app.periodic import dec, growth


READING = Path(__file__).resolve().parents[1] / 'data' / 'reading'
TOPICS = (
    '营收 收入 利润 增长 增速 增利 扣非 费用 毛利 盈利 业绩',
    '现金 回款 收现 应收 应付 营运 周转 账期 资金',
    '周期 拐点 供需 供给 需求 库存 存货 产能 订单 价格 销量',
    '股价 估值 市场预期 基本面 下跌 上涨',
    '投资 投入 资本开支 扩产 购建 折旧 回报',
    '负债 债务 融资 偿债 杠杆 流动性',
)
INDUSTRIES = re.compile(r'磷肥|煤电|煤化工|家电|银行|保险|油气|矿山|多矿种|钢铁|水泥|航运|地产|光伏|白酒')


def _lines(name):
    try:
        return (READING / name).read_text(encoding='utf-8-sig').splitlines()
    except (OSError, UnicodeError):
        return []


def _cards():
    for line in _lines('航哥逐篇研读.md'):
        fields = [part.strip() for part in line.strip().strip('|').split('|')]
        if len(fields) == 4 and fields[0].isdigit():
            yield fields[1], fields[2], fields[3]
    for line in _lines('多来源方法卡.md'):
        match = re.match(r'^\d+\.\s+\*\*([^*]+)\*\*[^。]+。(.+)。$', line.strip())
        if match:
            method, _, limit = match[2].rpartition('。')
            if method and limit:
                yield match[1], method, limit + '。'


def relevance(question, text):
    score = 0
    for topic in TOPICS:
        terms = topic.split()
        if any(term in question for term in terms) and any(term in text for term in terms):
            score += 2 + sum(3 for term in terms if term in question and term in text)
    return score


def reading_methods(report, question):
    industry = ((report.get('company_brief') or {}).get('industry') or {}).get('value') or ''
    matches = []
    for title, method, limit in _cards():
        text = title + method + limit
        if re.search(r'https?://|@|\d{5,}', text) or any(term not in industry for term in INDUSTRIES.findall(text)):
            continue
        score = relevance(question, text) + relevance(question, title)
        if score:
            matches.append((score, {'title': title[:36], 'test': method[:160], 'counterexample': limit[:120]}))
    return [item for _, item in sorted(matches, key=lambda pair: -pair[0])[:4]]


def annual_growth_check(report):
    changes, sources = [], []
    for fact in (report.get('diagnosis') or {}).get('facts', []):
        if (fact['id'] not in ('revenue', 'profit', 'deducted_profit') or fact.get('baseline') != '表内比较期'
                or fact.get('status') != 'consistent' or not fact.get('page') or not fact.get('evidence_id')
                or not re.fullmatch(r'20\d\d年度', fact.get('period') or '')):
            continue
        quote = (fact.get('quote') or '').replace(',', '').replace('−', '-')
        cells = re.findall(r'[-+]?\d+(?:\.\d+)?[%％]?', quote)
        if len(cells) != 4 or not cells[2].endswith(('%', '％')) or cells[3].endswith(('%', '％')) or re.search(r'[（(]\s*\d', quote):
            continue
        current, previous, stated, earlier = map(dec, cells)
        if current != dec(fact.get('current')) or previous != dec(fact.get('previous')):
            continue
        now, before = growth(current, previous), growth(previous, earlier)
        if now is None or before is None or abs(dec(now) - stated) > dec('0.06'):
            continue
        direction = '放缓' if dec(now) < dec(before) else '加快' if dec(now) > dec(before) else '持平'
        changes.append(f"{fact['label']}同比从上年的 {before}% 变为本年的 {now}%，增速{direction}。")
        sources.append({'report_id': report['id'], 'evidence_id': fact['evidence_id'], 'page': fact['page']})
    if changes:
        return {'title': '增长和增速是两件事', 'scope': '连续三个年度', 'text': ''.join(changes), 'sources': sources,
                'limit': '增速放缓不等于利润减少。两段同比不能单独证明行业进入周期末期，也不能据此预测股价。'}


def checked_readings(report, question):
    period = report.get('interim_view') or {}
    if period.get('risky'):
        return []
    cycle = report.get('cycle_reading') or {}
    cards = [*(report.get('reading_summary') or {}).get('cards', []), *period.get('diagnosis', []),
             *cycle.get('questions', [])]
    checks = []
    seen = set()
    for card in cards:
        text = card.get('detail', '')
        if not text or text in seen or not card.get('sources'):
            continue
        seen.add(text)
        checks.append({'title': card['title'], 'scope': card.get('scope') or cycle.get('scope', ''),
                       'text': text, 'limit': card.get('limit') or card.get('note', ''), 'sources': card['sources']})
    checks.sort(key=lambda item: -relevance(question, item['title'] + item['text']) - relevance(question, item['title']))
    if not period and re.search(r'增速|增长|放缓|周期|变缓', question) and (comparison := annual_growth_check(report)):
        checks.insert(0, comparison)
    return [item | {'id': f'c{index}'} for index, item in enumerate(checks[:6], 1)]


def question_research(report, question, market, *, local):
    methods = reading_methods(report, question) if local else []
    try:
        public = recent_disclosures(report, market, question=question)
    except (ValueError, OSError, IndexError, KeyError, TypeError):
        public = {'status': 'unavailable', 'sources': []}
    return {'methods': methods, 'public': public, 'checks': checked_readings(report, question)}
