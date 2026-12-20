"""Compare dated annual filings without substituting revised market snapshots."""

import re
from decimal import Decimal

from app.business_review import quarter_checks
from app.operations import compact


AMOUNT = r'(?:\d{1,3}(?:,\d{3})+|\d{1,16})(?:\.\d{1,6})?'
LABELS = {
    'revenue': '营业收入',
    'core': '归属于上市公司股东的扣除非经常性损益的净利润|归属于本公司股东的扣除非经常性损益的净利润|扣除非经常性损益后归属于上市公司股东的净利润',
    'cash': '经营活动产生的现金流量净额',
}
UNITS = {'元': 1, '千元': 1000, '万元': 10000, '百万元': 1000000}
RESTATED = re.compile('调整[前后]|重述[前后]')


class Incomparable(ValueError):
    pass


def adjusted_pair(header, tail, current, previous, year):
    markers = RESTATED.findall(header.split(f'{year}年{year-1}年')[-1])
    order = ''.join(markers).replace('重述', '调整')
    if order not in ('调整后调整前', '调整后调整前调整后调整前', '调整前调整后调整后调整前调整后'):
        return None
    if f'{year-2}年' not in header or '增减' not in header:
        return None
    rest = re.match(rf'[ \t]+([-−]?{AMOUNT})[ \t]+([+−-]?\d{{1,6}}(?:\.\d{{1,3}})?|\(\d+(?:\.\d+)?\))[%％]?[ \t]+[-−]?{AMOUNT}(?=\s|$)', tail)
    if not rest:
        return None
    base = rest[1] if order.startswith('调整前') else previous
    value = Decimal(current.replace(',', '').replace('−', '-'))
    prior = Decimal(base.replace(',', '').replace('−', '-'))
    disclosed = Decimal(rest[2].replace('−','-').replace('(','-').replace(')',''))
    tolerance = Decimal('0.5') * Decimal(10) ** disclosed.as_tuple().exponent
    if prior <= 0 or abs((value/prior-1)*100 - disclosed) > tolerance + Decimal('0.001'):
        return None
    return base


def pair(page, year, label):
    names = '|'.join(r'\s*'.join(name) for name in label.split('|'))
    pattern = rf'(?m)^[ \t]*(?:{names})(?:\s*[（(](百万元|万元|千元|元)[）)])?\s+([-−]?{AMOUNT})[ \t]+([-−]?{AMOUNT})(?=\s|$)'
    values = set()
    for match in re.finditer(pattern, page):
        header = compact(page[:match.start()])[-850:]
        if not re.search(rf'{year}年{year-1}年', header):
            continue
        if re.search('季度|半年度|母公司利润表|分部信息|美元|港元|欧元', header):
            continue
        units = re.findall(r'(?:单位[：:]?|人民币)(百万元|万元|千元|元)', header)
        unit = match[1] or (units[-1] if units else None)
        if not unit:
            continue
        previous = match[3]
        if RESTATED.search(header):
            previous = adjusted_pair(header, page[match.end():], match[2], previous, year)
            if not previous:
                continue
        values.add(tuple(float(Decimal(value.replace(',', '').replace('−', '-')) * UNITS[unit])
                         for value in (match[2], previous)))
    return next(iter(values)) if len(values) == 1 else None


def annual_pairs(pages, year):
    found = []
    for number, page in enumerate(pages[:32], 1):
        if not re.search('主要会计数据|主要财务数据|会计数据和财务指标', compact(page)):
            continue
        values = {key: pair(page, year, pattern) for key, pattern in LABELS.items()}
        if all(values.values()):
            found.append((values, number))
        elif '营业收入' in page and RESTATED.search(compact(page.split('营业收入')[0])[-300:]):
            raise Incomparable('调整列序或三项增减率未核实')
    if len(found) != 1:
        raise Incomparable('同页两列未确认')
    return found[0]


def signals(values):
    now = {key: value[0] for key, value in values.items()}
    base = {key: value[1] for key, value in values.items()}
    changes = {item['key']: item['change'] for item in quarter_checks(now, base, True)}
    return dict(revenue=changes['revenue'] > 0, joint=all(changes[key] > 0 for key in LABELS))


def eligible(doc, year):
    return (doc and doc['year'] == year and f'{year}-12-31' < doc['date'] <= f'{year+1}-04-30'
            and not re.search('更正|修订|更新|补充', doc['title']))


def replay(docs, reports):
    if len(docs) != 2 or docs[0]['year'] != docs[1]['year'] + 1:
        return dict(reason='缺相邻两份年报')
    if any(not eligible(doc, doc['year']) for doc in docs):
        return dict(reason='存在更新版本或披露不在次年四月底前')
    latest, prior = reports
    for report in reports:
        if not report.get('pairs'):
            return dict(reason=f"{report['year']} 年报：{report.get('pair_issue', '原件未确认')}")
    baseline, outcome = prior['pairs'], latest['pairs']
    if baseline['core'][0] != outcome['core'][1]:
        return dict(reason='后期扣非同期基数不一致')
    result = dict(year=prior['year'], inputs=baseline, outcome=outcome, actual=outcome['core'][0] > outcome['core'][1],
                  adjusted=[item['year'] for item in reports if item.get('adjusted')],
                  start_page=prior['pair_page'], end_page=latest['pair_page'], start_url=prior['url'], end_url=latest['url'],
                  **signals(baseline))
    if all(baseline[key][0] == outcome[key][1] for key in LABELS) and min(outcome['revenue']) > 0:
        sales, previous = outcome['revenue']
        core, old = outcome['core']
        scale = round((sales - previous) * old / previous, 2)
        result.update(scale=scale, margin=round(core - old - scale, 2))
    return result
