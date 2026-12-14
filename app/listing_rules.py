"""Evidence-based screening against the SZSE main-board rules effective 2026-04-24."""

import re
from decimal import Decimal

from app.automatic import AMOUNT, compact_with_positions
from app.core import UNITS
from app.periodic import dec

RULE_URL = 'https://www.szse.cn/lawrules/rule/stock/t20260424_620193.html'
QUOTE_URL = 'https://gu.qq.com/sz{code}/gp'
CAP_URL = 'https://data.eastmoney.com/gzfx/detail/{code}.html'
OPINIONS = r'标准的?无保留意见|带持续经营重大不确定性段落的无保留意见|包含与持续经营相关的重大不确定性段落的无保留意见|带强调事项段的无保留意见|无保留意见|保留意见|否定意见|无法表示意见'
BAD = {'否定意见', '无法表示意见'}


def annual_evidence(report, filing):
    year, url = filing['year'], filing['url']
    candidates = {}

    def add(key, label, value, page):
        if value is not None:
            candidates.setdefault(key, []).append(dict(label=label, value=str(value), page=page, url=url))

    for f in (report.get('diagnosis') or {}).get('facts', []):
        key = {'profit': 'profit', 'deducted_profit': 'deducted', 'profit_before_tax': 'total_profit',
               'revenue': 'revenue', 'equity': 'equity'}.get(f['id'])
        if key and f.get('period') == f'{year}年度' and f.get('unit') in UNITS and f.get('page') and dec(f.get('current')) is not None:
            add(key, f['label'], dec(f['current']) * UNITS[f['unit']], f['page'])
    aud = (report.get('profile') or {}).get('audit') or {}
    if aud.get('page') and re.fullmatch(OPINIONS, aud.get('value') or ''):
        add('audit', '财务报表审计意见', aud.get('value'), aud['page'])

    for e in report.get('evidence', []):
        if e.get('method') == 'ocr':
            continue
        t, _ = compact_with_positions(e['text'])
        page = e['page']
        if '内控审计报告披露情况披露' in t or '内部控制审计报告全文披露日期' in t:
            if m := re.search(rf'(?:内部控制|内控)审计报告意见类型({OPINIONS})', t):
                add('internal_audit', '财务报告内控审计意见', m[1], page)
        if page <= 25 and '主要会计数据和财务指标' in t and f'{year}年{year-1}年' in t:
            for key, label, pattern in (
                ('equity', '期末归母净资产', r'归属于上市公司股东的(?:净资产|所有者权益)[（(]元[）)]'),
                ('adjusted_revenue', '扣除后的营业收入', r'(?<![关无质的])(?:营业收入扣除后金额|扣除后的营业收入)(?:[（(]元[）)]|金额[（(]元[）)])'),
            ):
                if m := re.search(pattern + rf'({AMOUNT})(?![\d.])', t):
                    add(key, label, dec(m[1]), page)
            if re.search(rf'{year}年{year-1}年本年比上年增减{year-2}年', t):
                for key, label, pattern in (
                    ('profit', '归母净利润', r'归属于上市公司股东的净利润'),
                    ('deducted', '扣非归母净利润', r'归属于上市公司股东的扣除非经常性损益的净利润'),
                ):
                    if m := re.search(pattern + rf'[（(]元[）)]({AMOUNT})({AMOUNT})(?:{AMOUNT}%|—|不适用)({AMOUNT})(?![\d.])', t):
                        for i in range(3):
                            add(f'prior_{i}_{key}', f'{year-i} 年{label}', dec(m[i+1]), page)
        # Count already implemented dividends, not proposals or cash-flow-line proxies.
        if '现金分红' in t or '利润分配' in t:
            pattern = rf'(20\d{{2}})年度利润分配[^。]{{0,240}}?共计派发现金(?:红利|股利)?({AMOUNT})元[^。]{{0,40}}。[^。]{{0,90}}?实施完毕'
            for hit in re.finditer(pattern, t):
                if year - 2 <= int(hit[1]) <= year:
                    add('dividend_' + hit[1], f'{hit[1]} 年度已实施现金分红', dec(hit[2]), page)
    facts = {k: v[0] for k, v in candidates.items() if len({f['value'] if dec(f['value']) is None else dec(f['value']) for f in v}) == 1}
    payouts = [v for k, v in facts.items() if k.startswith('dividend_')]
    if payouts:
        facts['dividends'] = dict(label='已核实现金分红下限', value=str(sum(dec(f['value']) for f in payouts)), sources=payouts)
    return facts


def assess_rules(stock, year, facts, quotes, *, quote_stale=False, annual_note='', interim_holders=None, caps=None, min_quote_history=False):
    supported = re.fullmatch(r'00\d{4}', stock['code']) is not None
    if not supported:
        return {'supported': False, 'checks': [], 'notice': '本模块仅实现深交所主板 2026 年规则；不套用于其他板块。'}
    checks = []

    def add(key, group, article, title, condition, triggered, detail, *keys, sources=()):
        proof = list(sources)
        for k in keys:
            f = facts.get(k)
            if f:
                proof.extend(f.get('sources', [f]))
        checks.append(dict(id=key, group=group, article=article, title=title, condition=condition, detail=detail,
                           status='unknown' if triggered is None else 'met' if triggered else 'not_met', sources=proof))

    def n(key):
        return dec(facts.get(key, {}).get('value'))

    def val(key):
        return facts.get(key, {}).get('value')

    def money(value):
        return '未核实' if value is None else f'{value:,.2f} 元'

    star, st, trade, exit_fin, gov, illegal = '财务类 *ST', '其他风险警示 ST', '交易类退市', '财务类退市', '规范类 *ST／退市', '重大违法退市'
    earnings = [n(k) for k in ('total_profit', 'profit', 'deducted')]
    negative = True if any(v is not None and v < 0 for v in earnings) else False if all(v is not None for v in earnings) else None
    adjust = n('adjusted_revenue')
    low = adjust < 300_000_000 if adjust is not None else None
    combined = False if negative is False or low is False else True if negative and low else None
    add('loss_revenue', star, '9.3.1（一）、9.3.2', '亏损且扣后营收低于 3 亿元',
        '经审计利润总额、归母净利润、扣非归母净利润三者孰低为负，且扣除无关或无商业实质收入后低于 3 亿元。',
        combined, f'税前利润 {money(earnings[0])}；归母净利润 {money(earnings[1])}；扣非归母净利润 {money(earnings[2])}；扣后营收 {money(adjust)}。' +
        (' 三个利润值均非负，不构成组合条件。' if negative is False else ' 普通营收不能替代扣后营收。'),
        'total_profit', 'profit', 'deducted', 'adjusted_revenue')
    equity, audit, internal = n('equity'), val('audit'), val('internal_audit')
    add('net_assets', star, '9.3.1（二）', '期末归母净资产为负', '最近经审计年末归母净资产低于 0。',
        equity < 0 if equity is not None else None, f'年度数据：{money(equity)}。', 'equity')
    add('audit', star, '9.3.1（三）', '年度财务审计意见', '无法表示意见或否定意见。',
        audit in BAD if audit else None, f'提取到：{audit or "未核实"}。保留意见不是本项首次 *ST 条件。', 'audit')
    add('restatement', star, '9.3.1（四）', '追溯重述', '年度重述后触及亏损与扣后收入组合或净资产为负。', None,
        '本次未逐份重建差错更正后的年度数据；不能用原报数据排除此项。')
    add('financial_penalty', star, '9.3.1（五）', '证监会处罚重算', '处罚决定确认更正后触及年度量化红线。', None,
        '未取得可用于这一条的处罚事实与重算数据；公告检索无命中不能排除。')
    add('star_other', star, '9.3.1（六）', '交易所认定的其他情形', '以交易所正式认定为准。', None, '不由程序推定。')
    prior = [(n(f'prior_{i}_profit'), n(f'prior_{i}_deducted')) for i in range(3)]
    prior[0] = tuple(a if a is not None else b for a, b in zip(earnings[1:], prior[0]))
    clean_year = next((i for i, (a, b) in enumerate(prior) if a is not None and b is not None and min(a, b) >= 0), None)
    continuous_loss = all(any(v is not None and v < 0 for v in pair) for pair in prior)
    going_concern = audit is not None and '持续经营' in audit and '重大不确定' in audit
    years_detail = '；'.join(f'{year-i} 年归母／扣非 {money(a)}／{money(b)}' for i, (a, b) in enumerate(prior)
                            if year and (a is not None or b is not None))
    add('three_losses', st, '9.8.1（七）', '连续三年亏损且持续经营存疑',
        '最近三个会计年度，归母净利润与扣非归母净利润孰低均为负，且最新年度审计报告显示持续经营不确定。',
        False if clean_year is not None else True if continuous_loss and going_concern else None,
        (years_detail + '。' if years_detail else '') + (f'{year-clean_year} 年已打断连续亏损条件。' if clean_year is not None else
         '已取齐三年亏损及最新审计持续经营不确定性证据。' if continuous_loss and going_concern else '未取齐三年同口径利润与持续经营证据。'),
        'profit', 'deducted', 'audit', *(f'prior_{i}_{k}' for i in range(3) for k in ('profit', 'deducted')))
    dividends = n('dividends')
    profit_30 = sum(pair[0] for pair in prior) * Decimal('0.10') if all(pair[0] is not None for pair in prior) else None
    amount_enough = dividends is not None and dividends >= 50_000_000
    ratio_enough = dividends is not None and profit_30 is not None and dividends >= profit_30
    dividend_excluded = amount_enough or ratio_enough or (earnings[1] is not None and earnings[1] <= 0)
    dividend_proof = ('已达到 5000 万元，不满足金额条件。' if amount_enough else '已达到年均净利润的 30%，不满足比例条件。' if ratio_enough else
                      '最新年度归母净利润未为正，不满足盈利前提。' if dividend_excluded else '未核实的分红、回购注销或例外不按零处理。')
    add('dividends', st, '9.8.1（九）、9.8.3', '分红不足',
        '最近年度盈利且合并、母公司年末未分配利润均为正；近三年累计分红同时低于年均净利润的 30% 和 5000 万元（另有规定例外）。',
        False if dividend_excluded else None,
        f'已核实三年窗口内实际分红至少 {money(dividends)}；三年平均归母净利润的 30%：{money(profit_30)}。 {dividend_proof}',
        'dividends', *(f'prior_{i}_profit' for i in range(3)))
    add('internal_st', st, '9.8.1（四）', '最新年度内控审计', '财务报告内控为否定或无法表示意见，或者未按规定披露。',
        internal in BAD if internal else None, f'披露意见：{internal or "未核实；未识别不等于未披露"}。', 'internal_audit')
    for key, item, title, condition, detail in (
        ('funds', '一', '严重非经营性资金占用', '达到 1000 万元或最近一期经审计净资产绝对值的 5%，且不具备可行方案或预计一个月内不能解决。', '需责任方、占用余额、审计净资产和解决期限。'),
        ('guarantee', '二', '严重违规担保', '对合并范围外主体的违规担保达到 1000 万元或审计净资产绝对值的 5%，且不具备可行方案或预计一个月内不能解决。', '正常担保金额不能替代违规担保余额。'),
        ('board', '三', '董事会或股东会无法运作', '会议无法正常召开并形成决议。', '需核实最新会议和治理事实。'),
        ('shutdown', '五', '生产经营严重受影响', '生产经营严重受影响且预计三个月内不能恢复。', '需经营停顿、范围和预计恢复时间；财务波动不能替代。'),
        ('bank_freeze', '六', '主要银行账户被冻结', '冻结的是主要银行账户。', '需核实账户用途、冻结事实和最新状态，普通诉讼不等于本项。'),
        ('false_statement_st', '八', '处罚事先告知中的财务虚假记载', '证监会事先告知书确认年报财务指标存在虚假记载，且未触及重大违法退市。', '需事先告知书原文及认定事实。'),
        ('st_other', '十', '其他会损害投资权益的情形', '依交易所认定。', '不由程序推定。'),
    ):
        add(key, st, f'9.8.1（{item}）' + ('、9.8.2' if item in '一二' else ''), title, condition, None, detail)

    qsrc = {'url': QUOTE_URL.format(code=stock['code']), 'label': '腾讯行情 · 不复权日线'}
    for key, title, item, days, threshold, field, unit in (
        ('price', '连续低于 1 元', '四', 20, 1, 1, '元'), ('volume', '120 个交易日成交量不足', '一', 120, 5_000_000, 2, '股'),
    ):
        window = quotes[-days:]
        ready = stock.get('a_only') is True and len(quotes) >= days + (20 if min_quote_history else 0) and not quote_stale
        value = (min(r[field] for r in window) if key == 'price' else sum(r[field] for r in window)) if ready else None
        met = (all(r[field] < threshold for r in window) if key == 'price' else value < threshold) if ready else None
        condition = '仅发行 A 股：最近 20 个有效交易日收盘价均低于 1 元。' if key == 'price' else '仅发行 A 股：连续 120 个有效交易日累计成交量低于 500 万股。'
        detail = (f'{window[0][0]} 至 {window[-1][0]}：' + (f'最低收盘价 {value:g} 元，最近一日 {window[-1][1]:g} 元。' if key == 'price' else f'累计 {value:,} {unit}。')) if ready else (
            'A/B 股类别未核实或存在 B 股，本行不能用单一 A 股行情代替。' if stock.get('a_only') is not True else '未取得足够且及时的完整交易数据，或未能确认已过首次上市的前 20 个交易日。')
        add(key, trade, f'9.2.1（{item}）', title, condition, met, detail, sources=[qsrc] if ready else [])
    window = quotes[-20:]
    cap_values = [dec((caps or {}).get(row[0])) for row in window]
    cap_ok = stock.get('a_only') is True and not quote_stale and len(quotes) >= (40 if min_quote_history else 20) and all(v is not None and v > 0 for v in cap_values)
    add('market_cap', trade, '9.2.1（六）', '连续低于 5 亿元市值', '连续 20 个交易日收盘总市值均低于 5 亿元。',
        all(v < 500_000_000 for v in cap_values) if cap_ok else None,
        (f'{window[0][0]} 至 {window[-1][0]}：最低收盘总市值 {money(min(cap_values))}，最近一日 {money(cap_values[-1])}。' if cap_ok
         else '未取得与最近 20 个有效交易日匹配的收盘总市值；不拿流通市值或季末股本替代。'),
        sources=[{'url': CAP_URL.format(code=stock['code']), 'label': '东方财富 · 历史总市值'}, qsrc] if cap_ok else [])
    holders_detail = '缺连续交易日股东人数；单个报告期末不能替代。'
    if interim_holders:
        holders_detail += f"本报告期末普通股股东 {interim_holders['value']} 人，仅供对照。"
    add('holders', trade, '9.2.1（八）', '股东人数不足', '连续 20 个交易日股东人数少于 2,000 人。', None, holders_detail,
        sources=[interim_holders] if interim_holders else [])
    add('trade_other', trade, '9.2.1（九）', '其他交易类情形', '以交易所认定为准。', None, '不由程序推定。')
    add('financial_exit', exit_fin, '9.3.12', '财务类 *ST 后的终止上市',
        '本组须先确认因财务类被 *ST，并定位实际触及年度的次一年度。', None,
        '没有经核实的财务类 *ST 生效原因与适用次年，不能把一次亏损、一次审计意见或季报变差判为退市。')
    for key, item, title, condition, observed, keys in (
        ('exit_loss', '一', '亏损且扣后营收低于 3 亿元', '适用次年利润三者孰低为负且扣后营收低于 3 亿元。', checks[0]['detail'], ('total_profit', 'profit', 'deducted', 'adjusted_revenue')),
        ('exit_equity', '二', '净资产为负', '适用次年经审计年末归母净资产为负。', f'年末归母净资产 {money(equity)}。', ('equity',)),
        ('exit_audit', '三', '年度财务审计异常', '适用次年财务报告被出具保留、否定或无法表示意见。', f'年度财务审计：{audit or "未核实"}。', ('audit',)),
        ('exit_restatement', '四', '追溯重述触及红线', '适用次年追溯重述后触及亏损与扣后营收组合或净资产为负。', '未重算适用年度更正数据。', ()),
        ('exit_ic', '五、六', '内控审计异常或未披露', '适用次年内控审计为否定、无法表示或未按规定披露；未披露条款有重整或重组等例外。', f'年度内控审计：{internal or "未核实"}。', ('internal_audit',)),
        ('exit_filing', '七', '年报逾期或董事未保证', '未在法定期限内披露过半数董事保证真实、准确、完整的年报。', '未核定适用年度、披露时限与董事签署。', ()),
        ('exit_apply', '八、九、十', '撤销申请逾期、不获同意或其他认定', '符合撤销条件但未按期申请、申请未获交易所同意或其他认定。', '未核实撤销申请及交易所决定。', ()),
    ):
        add(key, exit_fin, f'9.3.12（{item}）', title, condition, None,
            (f'{year} 年度参考：' if year and keys else '') + observed + ' 尚未核实财务类 *ST 的适用期。', *keys)
    add('internal_two_years', gov, '9.4.1（六）', '连续两年内控审计', '连续两个会计年度内控审计为否定、无法表示或未按规定披露。',
        False if internal and internal not in BAD else None, f'最新年度：{internal or "未核实"}。本行核对的是最近两年首次警示条件。', 'internal_audit')
    add('internal_exit', gov, '9.4.18（六）', '内控类 *ST 后仍有内控审计异常', '因连续两年内控审计异常被 *ST 后，首个年度内控审计为否定、无法表示或未按规定披露。',
        None, '未确认内控类 *ST 的生效记录、适用年度和退市判断期间。', 'internal_audit')
    timely = [facts.get('annual_timely'), facts.get('h1_timely')]
    disclosure_dates = '；'.join(f"{f['year']} 年{label}于 {f['date']} 披露" for f, label in zip(timely, ('年报', '半年报')) if f)
    add('report_late', gov, '5.2.2、9.4.1（一）', '年报／半年报未按期披露',
        '年报应在年度结束后四个月内、半年报在上半年结束后两个月内披露；逾期且停牌两个月仍未披露触及 *ST。',
        False if all(timely) else None,
        (disclosure_dates + '。' if disclosure_dates else '') + ('两份最近已到截止日的报告均按期披露。' if all(timely) else '尚未验证全部披露与停牌时间线。'),
        sources=[{'url': f['url'], 'label': f"{f['year']} 年{label}原件"} for f, label in zip(timely, ('年报', '半年报')) if f])
    add('report_late_exit', gov, '9.4.18（一）', '披露逾期 *ST 后仍未补报',
        '逾期被 *ST 起两个月内仍未披露过半数董事保证真实、准确、完整的定期报告。',
        None, '缺适用 *ST 的生效记录、需补报文件和董事保证时间线。')
    for key, items, title, cond, desc in (
        ('directors', '二', '半数以上董事无法保证定期报告', '半数以上董事无法保证年报或半年报真实、准确、完整，停牌两个月仍未改正；实施 *ST 后另看两个月期限。', '未验证全体董事签署情况及停牌、整改时间线。'),
        ('remediation', '三、四', '重大差错或信息披露／规范运作缺陷未整改', '监管责令改正或交易所要求整改，逾期后停牌两个月仍未完成；实施 *ST 后再看整改期限。', '缺监管函件、整改期限与状态。'),
        ('funds_exit', '五', '重大占款且逾期未整改', '非经营性占款达到 2 亿元或审计净资产绝对值的 30%，被责令改正且逾期，停牌两个月仍未改正。', '缺经核实余额及监管整改时间线。'),
        ('distribution', '七', '股本或公众持股分布不达标', '连续 20 个交易日不具备上市条件，且规定期限内未解决。', '单日总股本和普通股股东人数不等于合规的公众持股比例序列。'),
        ('court', '八、九', '强制解散、重整或破产', '可能被依法强制解散或法院受理重整、和解、破产清算，可能先 *ST；退市还须核查法定条件成就或法院裁定破产。', '缺已核实的司法裁定或主管机关正式文件。'),
        ('governance_other', '十', '其他规范类情形', '依交易所认定；被 *ST 后未申请或申请未获同意也有退市条款。', '不由程序推定。'),
    ):
        add(key, gov, f'9.4.1（{items}）、9.4.18', title, cond, None, desc)
    add('fraud_issuance', illegal, '9.5.2（一）、（二）', '欺诈发行或重组上市', '以证监会处罚决定或生效有罪裁判确认的发行／重组材料虚假记载等为准。', None, '财报涨跌不能替代监管或法院认定。')
    for key, item, title, condition in (
        ('false_retrospective', '三', '造假掩盖实际退市指标', '处罚查实的更正值按各适用年度规则复算，已实际触及财务退市情形。'),
        ('false_single', '四', '一年重大财务造假', '2024 年度起：指定科目造假达到 2 亿元且超过对应披露口径绝对值的 30%。'),
        ('false_two', '五', '连续两年重大财务造假', '2024 年度起：指定科目连续两年造假合计达到 3 亿元且超过对应披露口径绝对值合计的 20%。'),
        ('false_three', '六', '连续三年财务指标造假', '2020 年度起：监管处罚查实连续三年披露的指定财务指标有虚假记载。'),
        ('false_transition', '七', '历史过渡期两年重大财务造假', '2020 至 2024 年度：指定科目连续两年造假合计达到 5 亿元且超过对应披露口径绝对值合计的 50%。'),
        ('false_other', '八', '其他严重损害证券市场秩序', '交易所按事实、性质、情节及社会影响认定。'),
    ):
        add(key, illegal, f'9.5.2（{item}）', title, condition, None, '未核实对应的证监会处罚事实、适用年度及金额或交易所认定；原财报不能排除造假。')
    add('safety_violation', illegal, '9.5.1（二）、9.5.6', '公共、生态、生产等安全领域重大违法', '核对法定严重情形和主管机关处理结果。', None, '不能仅按行业或事故关键词判断。')
    return {'supported': True, 'code': stock['code'], 'year': year, 'rule_url': RULE_URL, 'checks': checks,
            'annual_note': annual_note, 'notice': '按已取得证据对照条款，不是交易所决定或预测。未核实和未触及是两种结果。'}
