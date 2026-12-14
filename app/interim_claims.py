"""Check interim opinions against already assessed facts and their original pages."""

import re
import unicodedata
from decimal import Decimal

from app.claims import INFER, _direction
from app.periodic import dec

METRICS = {
    'net_margin': r'归母净利率|净利润率|净利率', 'gross_margin': r'毛利率',
    'deducted_profit': r'扣非(?:归母)?(?:净利润|利润|净利)?', 'profit': r'归母净利润|归母利润|净利润|净利|利润',
    'free_cashflow': r'自由现金流', 'cashflow': r'经营(?:活动产生的|性)?现金流(?:量净额)?|现金流',
    'revenue': r'营业收入|营收|收入', 'capex': r'资本开支|资本支出',
    'leverage': r'资产负债率', 'liabilities': r'总负债|负债(?:合计)?', 'assets': r'总资产|资产总计',
    'money': r'货币资金', 'receivables': r'应收账款|应收', 'inventory': r'存货|库存',
}
LABELS = dict(zip(METRICS, ('归母净利率', '毛利率', '扣非归母净利润', '归母净利润', '估算自由现金流', '经营现金流净额',
                           '营业收入', '现金资本开支', '资产负债率', '负债合计', '资产总计', '货币资金', '应收账款', '存货')))
MATCH = re.compile('|'.join(f'(?P<{k}>{words})' for k, words in METRICS.items()))
BALANCE = {'leverage', 'liabilities', 'assets', 'money', 'receivables', 'inventory'}
PARTS = re.compile(r'[,;。!\n]|但(?:是)?|同时|而且|并且')
TOTAL = re.compile('累计|上半年|半年(?:报|来)?|前三季(?:度)?|年初至')
SINGLE = re.compile('单季|本季(?:度)?|[一二三四1234]季(?:度|报)|第[一二三四1234]季')
QUARTERS = dict(zip('一二三四1234', (1, 2, 3, 4) * 2))
YEAR = re.compile(r'(20\d{2})\s*年')
NUMBER = re.compile(r'([+−-]?\d+(?:\.\d+)?)\s*(个百分点|%|亿元|万元|元)')
UNITS = {'元': 1, '万元': 10000, '亿元': 100000000}
QUERY = re.compile(r'怎样|怎么样|如何|多少|有没有|是否|吗|\?')
POSITIVE = re.compile(r'增长|上涨|增加|上升|提高|改善|涨|增了')
NEGATIVE = re.compile(r'下降|下滑|回落|减少|降低|恶化|下跌|跌|降了')
UNSUPPORTED = re.compile(r'增速(?:放缓|加快|下降|回落|提高|放慢)|利润总额|营业利润|营业外收入|母公司净利润|单价|市占率|同比.*环比|环比.*同比|去年(?:全年|的)|上年度全年|下半年|全年|单月|[1-9]月份|翻倍|翻番|竞争力|议价权|造假|股价|分产品')
GT = re.compile(r'超过|大于|高于|多于')
LT = re.compile(r'低于|小于|不到|少于')
LE = re.compile(r'不超过|不高于|至多|以下')
GE = re.compile(r'不低于|不少于|至少|以上')
TRANSITION = re.compile(r'(?:由|从)(正|负|净流入|净流出)(?:值)?转(?:为)?(正|负|净流入|净流出)')
LEVEL = re.compile(r'为(正|负|零)|(?<!转为)(净流入|净流出|亏损|盈利)(?:了)?[?。]?$')


def period_scope(view, scope):
    if scope == 'balance':
        return '期末较上年末'
    if scope == 'single' or view['quarter'] == 1:
        return '单季'
    return '半年累计' if view['quarter'] == 2 else '前三季度累计'


def _scope(text, view, key):
    if (years := {int(y) for y in YEAR.findall(text)}) and years != {view['year']}:
        return None, '', '陈述中的年份不是本报告的报告期。'
    # A named reporting period must match; generic "本季" can be used for a derived Q2.
    named = re.findall(r'第?([一二三四1234])季(?:度|报)?', text.replace('前三季', '累计'))
    if any(QUARTERS[q] != view['quarter'] for q in named) or (
            ('前三季' in text and view['quarter'] != 3) or ('上半年' in text and view['quarter'] != 2)):
        return None, '', '陈述指定的报告期与当前财报不一致。'
    if key in BALANCE:
        if re.search(r'同比|环比|上季|上年同期', text):
            return None, '', '期末余额目前只与上年末比较，不能当成同比或环比。'
        return 'balance', 'previous', ''
    qoq = bool(re.search(r'环比|(?:较|比)(?:上季|上个季度|上一季度)', text))
    total = bool(TOTAL.search(text))
    if total and (qoq or SINGLE.search(text.replace('前三季度', '累计'))):
        return None, '', '累计值不能与单季值混比，请分别写明口径。'
    scope = 'total' if total or (view['half_year'] and not (qoq or SINGLE.search(text))) else 'single'
    return scope, 'qoq' if qoq else 'yoy', ''


def _sources(row, comparison):
    basis_key = 'prior_sources' if comparison == 'qoq' else 'yoy_sources'
    entries = row.get('sources', []) + row.get(basis_key, [])
    return list({(s['report_id'], s['evidence_id']): s for s in entries}.values())


def _direction_of(clause):
    if LEVEL.search(clause) or TRANSITION.search(clause):
        return None
    if re.search(r'增速|增幅|涨幅|降幅', clause) and NUMBER.search(clause):
        return 'down' if '降幅' in clause else 'up'
    direction = _direction(clause)
    if direction and direction not in ('up', 'down'):
        return direction
    if NEGATIVE.search(clause):
        return 'down'
    if POSITIVE.search(clause):
        return 'up'
    return direction


def _compare(clause, current, previous, rate, prefix, unit):
    direction = _direction_of(clause)
    ask = bool(QUERY.search(clause))
    amount_text = f'{current:.2f}{"%" if unit == "%" else " 元"}'
    actual = f'{prefix}为 {amount_text}'
    gap = current - previous if previous is not None else None
    report_rate = f'{rate:+.2f}{" 个百分点" if unit == "%" else "%"}' if rate is not None else None
    if transition := TRANSITION.search(clause):
        if previous is None:
            return 'unverifiable', actual + '；缺少可比基期，不能核对正负转换。'
        positive = ('正', '净流入')
        sign_matches = lambda value, word: value > 0 if word in positive else value < 0
        ok = sign_matches(previous, transition[1]) and sign_matches(current, transition[2])
        return ('consistent' if ok else 'contradicted'), f'{prefix}基期为 {previous:.2f}{unit}，本期为 {amount_text}。'
    if not direction and (level := LEVEL.search(clause)):
        if re.search(r'同比|环比', clause) or re.search(r'没有|并未|不是|未|不', clause):
            return 'unverifiable', actual + '；本次不能把这类表述等同于金额涨跌。'
        category = level[1] or level[2]
        ok = current > 0 if category in ('正', '盈利', '净流入') else current == 0 if category == '零' else current < 0
        return ('consistent' if ok else 'contradicted'), actual + '。'
    if not direction and ask and not (GT.search(clause) or LT.search(clause)):
        return 'answered', actual + (f'，可比变化 {report_rate}。' if report_rate else '。')
    numbers = NUMBER.findall(clause)
    if len(numbers) > 1:
        return 'unverifiable', actual + '；同一句有多个数值，请分句核对。'
    if numbers:
        number, stated_unit = numbers[0]
        stated = Decimal(number.replace('−', '-'))
        change = bool(direction or re.search('同比|环比|变动', clause))
        if not change:
            if stated_unit in UNITS and unit == '元':
                stated *= UNITS[stated_unit]
            elif not (stated_unit == unit == '%'):
                return 'unverifiable', actual + '；陈述的单位与指标不一致。'
            value, desc = current, actual
            tolerance = Decimal('.01')
        elif stated_unit in UNITS and unit == '元':
            value, stated = gap, stated * UNITS[stated_unit]
            desc = f'{prefix}金额变化 {gap:+.2f} 元' if gap is not None else ''
            tolerance = Decimal('.01')
        elif (unit == '元' and stated_unit == '%') or (unit == '%' and stated_unit == '个百分点'):
            value, desc = rate, f'{prefix}变化 {report_rate}'
            tolerance = Decimal('1') if '约' in clause else Decimal('.10')
        else:
            return 'unverifiable', actual + '；比率变化用百分点，不能和百分比混用。'
        if value is None:
            return 'unverifiable', actual + '；缺少可比基期，或基期不为正，不能核对该变化幅度。'
        if change and direction in ('up', 'down'):
            if direction == 'down' and stated >= 0:
                stated = -stated
            elif direction == 'up' and stated < 0:
                return 'unverifiable', '“增长”与负数在句中矛盾，请明确要核对的方向。'
        # For "下降超过 X" compare decline magnitudes, not signed values.
        sign = -1 if change and direction == 'down' else 1
        observed, target = value * sign, stated * sign
        if LE.search(clause):
            ok = observed <= target
        elif GE.search(clause):
            ok = observed >= target
        elif GT.search(clause):
            ok = observed > target
        elif LT.search(clause):
            ok = observed < target
        else:
            ok = abs(value - stated) <= tolerance
        return ('consistent' if ok else 'contradicted'), desc + '。'
    if re.search(r'(?<!\d)\d+(?!\d|\s*年|\s*季)', clause):
        return 'unverifiable', actual + '；数值缺少可识别的单位。'
    if not direction:
        return 'unverifiable', actual + '；未识别到明确的变化方向或数值。'
    actual_change = gap if gap is not None else rate
    if actual_change is None:
        return 'unverifiable', actual + '；缺少这个比较口径的可比数据。'
    desc = f'{prefix}变化 {report_rate}' if report_rate is not None else f'{prefix}较基期变动 {actual_change:+.2f} 元'
    ok = {'up': actual_change > 0, 'down': actual_change < 0, 'flat': actual_change == 0,
          'not_up': actual_change <= 0, 'not_down': actual_change >= 0}[direction]
    if re.search(r'大幅|显著|明显|大涨|大跌', clause) and rate is not None and direction in ('up', 'down'):
        floor = Decimal(3 if unit == '%' else 30)
        if ok and abs(rate) < floor:
            return 'partial', f'{desc}；方向吻合，未达到火眼“大幅”的参考阈值（{floor}{" 个百分点" if unit == "%" else "%"}）。'
    return ('consistent' if ok else 'contradicted'), desc + '。'


def _atom(view, clause, tables):
    keys = list(dict.fromkeys(m.lastgroup for m in MATCH.finditer(clause)))
    if (len(keys) != 1 or UNSUPPORTED.search(clause) or '百分之' in clause or
            (re.search(r'上年同期|去年同期|上一季度|上个季度|上季度', clause) and
             not re.search(r'(?:较|比)(?:上年同期|去年同期|上一季度|上个季度|上季度)', clause))):
        return {'clause': clause, 'metrics': keys, 'verdict': 'unverifiable', 'sources': [],
                'detail': '本次未能确定可比指标或口径。可把观点拆成一句一个指标，并注明单季、累计、同比或环比。'}
    k = keys[0]
    scope, basis, reason = _scope(clause, view, k)
    row = tables.get(scope, {}).get(k)
    scope_text = period_scope(view, scope)
    comparison = '' if scope == 'balance' else '环比' if basis == 'qoq' else '同比'
    if not reason and not row:
        reason = f'未提取到{scope_text}{LABELS[k]}的可核对数据，本次不判断。'
    if reason:
        verdict, sources = 'unverifiable', []
    else:
        current = dec(row.get('current') if scope == 'single' else row.get('value'))
        previous = dec(row.get('prior' if basis == 'qoq' else 'yoy_previous' if scope == 'single' else 'previous'))
        rate = dec(row.get(basis)) if basis != 'previous' else None
        if view['risky'] or (basis == 'qoq' and row.get('delta') is None) or (basis == 'yoy' and row.get('yoy_na')):
            previous = rate = None
        if current is None:
            return {'clause': clause, 'metrics': keys, 'verdict': 'unverifiable',
                    'detail': '未取得本期金额。', 'sources': _sources(row, basis)}
        if previous is not None:
            gap = current - previous
            rate = gap if row['unit'] == '%' else gap / previous * 100 if previous > 0 else None
        display_comparison = comparison if _direction_of(clause) or TRANSITION.search(clause) or re.search('同比|环比', clause) else ''
        verdict, reason = _compare(clause, current, previous, rate, scope_text + LABELS[k] + display_comparison, row['unit'])
        if basis == 'yoy' and previous is None and rate is not None and row.get('yoy_basis') == 'disclosed':
            reason += ' 同比取自报告披露，未取得基期金额供独立复算。'
        sources = _sources(row, basis)
    return {'clause': clause, 'metrics': keys, 'verdict': verdict, 'detail': reason, 'sources': sources}


def check_interim_claim(view, text):
    normalized = unicodedata.normalize('NFKC', text)
    normalized = re.sub(r'(?<=\d),(?=\d{3}(?:\D|$))', '', normalized)
    head, infer, tail = normalized, '', ''
    if found := INFER.search(normalized):
        head, infer, tail = normalized[:found.start()], found.group(), normalized[found.end():]
    tables = {scope: {row['key']: row for row in view[field]} for scope, field in
              [('single', 'rows'), ('total', 'cumulative'), ('balance', 'balance')]}
    clauses = [p.strip() for p in PARTS.split(head) if p.strip()]
    atoms, previous_metric, previous_scope = [], '', ''
    for clause in (clauses or [head or normalized])[:12]:
        matches = list(MATCH.finditer(clause))
        resolved = clause
        if not matches and previous_metric and re.match(r'^(?:仍|却|反而)?\s*(?:同比|环比)', clause):
            resolved = previous_scope + previous_metric + clause
        atoms.append(_atom(view, resolved, tables) | {'clause': clause})
        if len(matches) == 1:
            previous_metric = matches[0].group()
            marker = TOTAL.search(clause) or SINGLE.search(clause)
            previous_scope = marker.group() if marker else ''
        elif len(matches) > 1:
            previous_metric = previous_scope = ''
    leaps = []
    if tail.strip():
        leaps.append({'id': 'cause', 'trigger': infer, 'title': '推论尚未证实',
                      'why': f'“{tail.strip(" 。！？?!")}”不能由上面的财务变化直接推出。单季回落不能证明持续收缩，利润率变化也不能单独证明竞争力或议价权变化。',
                      'support': [], 'counter': [], 'needs': []})
    counts = {k: sum(a['verdict'] == k for a in atoms) for k in ('consistent', 'partial', 'contradicted', 'unverifiable')}
    answered = sum(a['verdict'] == 'answered' for a in atoms)
    return {'text': text, 'period': True, 'atoms': atoms, 'counts': counts, 'leaps': leaps,
            'headline': ('以下是当前报告中可核对的数字。' if answered else
                         f'{sum(counts.values())} 条观点：{counts["consistent"]} 条一致，{counts["contradicted"]} 条不符，'
                         f'{counts["partial"]} 条部分成立，{counts["unverifiable"]} 条无法核对。'),
            'conclusion': infer + tail, 'signals': [], 'explanations': [],
            'notice': '本地核对，不调用模型。未注明时，一季报和三季报按单季、半年报按半年累计，增长方向默认与上年同期比较。'}
