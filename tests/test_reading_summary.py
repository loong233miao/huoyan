import unittest
from copy import deepcopy

from app.reading_summary import reading_summary


def page(n, text='', **extra):
    return {'id': f'p{n}', 'page': n, 'text': text, **extra}


def source(n):
    return {'report_id': 'r1', 'page': n, 'evidence_id': f'p{n}'}


def metric(key, amount, number=7, **extra):
    return {'key': key, 'unit': '元', 'value': amount, 'sources': [source(number)], **extra}


CHANGE_TABLE = '''主要会计数据和财务指标发生变动的情况及原因
项目 2026 年 9 月 30 日 2025 年 12 月 31 日 变动幅度 主要变动原因
应收账款 17,308,992,235.00 6,276,876,022.07 175.76% 主要原因是本期销售收入大幅增
长带来应收账款相应增加。
存货 23,877,702,028.48 12,680,707,624.68 88.30% 主要原因是备货增加。'''


def quarter(text=CHANGE_TABLE):
    return {'id': 'r1', 'evidence': [page(2), page(3, text), page(7), page(8), page(10)], 'interim_view': {
        'year': 2026, 'quarter': 3, 'risky': False,
        'rows': [{'key': 'profit', 'unit': '元', 'current': '8586789313.48', 'sources': [source(2)]}],
        'cumulative': [metric('cashflow', '8008444194.49', 10), metric('capex', '9160875564.49', 10),
                       metric('profit', '22237939006.75', 2)],
        'balance': [metric('receivables', '17308992235.00', previous='6276876022.07')],
    }}


class ReadingSummaryTests(unittest.TestCase):
    def test_annual_margin_uses_unrounded_change_from_diagnosis(self):
        facts = [dict(id=key, **source(5)) for key in ('statement_revenue', 'cost')]
        gross = {'id': 'gross_margin', 'current': '42.04', 'previous': '33.80', 'change_pp': '8.23'}
        report = {'id': 'r1', 'evidence': [page(5)], 'diagnosis': {'facts': facts, 'indicators': [gross]}}
        detail = reading_summary(report)['cards'][0]['detail']
        self.assertIn('8.23 个百分点', detail)
        self.assertNotIn('8.24 个百分点', detail)

    def test_working_capital_offsets_are_not_customer_receipts(self):
        rows = [dict(id=key, current=amount, **source(4)) for key, amount in
                [('inventory', '-30000'), ('receivables', '-20000'), ('payables', '40000')]]
        report = {'id': 'r1', 'evidence': [page(4)], 'bridge': {
            'status': 'balanced', 'unit': '元', **source(4), 'rows': rows,
            'total': {'current': '90000', **source(4)}, 'net_profit': {'current': '100000'}}}
        card = next(card for card in reading_summary(report)['cards'] if card['id'] == 'working_capital')
        self.assertIn('净占用 1.00 万元', card['detail'])
        self.assertIn('抵消了部分', card['detail'])
        self.assertIn('回款', card['limit'])
        self.assertNotIn('overview', reading_summary(report))
        report['bridge']['total']['previous'] = '60000'
        report['bridge']['net_profit']['previous'] = '100000'
        overview = reading_summary(report)['overview']
        self.assertIn('从 0.60 元升至 0.90 元', overview['detail'])
        self.assertIn('占用 1.00 万元', overview['detail'])
        report['bridge']['total']['previous'] = '89999'
        self.assertNotIn('overview', reading_summary(report))
        report['bridge']['total']['previous'] = '60000'
        for version in [dict(report['bridge'], rows=rows[:2]), dict(report['bridge'], status='unbalanced'),
                        dict(report['bridge'], checks=[{'ok': False}])]:
            cards = reading_summary(dict(report, bridge=version))['cards']
            self.assertNotIn('working_capital', [card['id'] for card in cards])
        report['evidence'][0]['method'] = 'ocr'
        self.assertFalse(reading_summary(report)['cards'])
        self.assertNotIn('overview', reading_summary(report))

    def test_quarter_checks_original_table_and_same_scope_cash(self):
        cards = {c['id']: c for c in reading_summary(quarter())['cards']}
        cash = cards['cash']
        self.assertIn('80.08 亿元', cash['detail'])
        self.assertIn('91.61 亿元', cash['detail'])
        self.assertIn('11.52 亿元', cash['detail'])
        self.assertIn('0.36 元', cash['detail'])
        self.assertEqual(cash['scope'], '前三季度累计')
        self.assertIn('175.76%', cards['receivables']['detail'])
        self.assertEqual(cards['receivables']['disclosure'], '主要原因是本期销售收入大幅增长带来应收账款相应增加。')
        self.assertIn(source(3), cards['receivables']['sources'])
        self.assertIn('不能', cards['receivables']['limit'])

    def test_cash_does_not_mix_single_quarter_and_cumulative(self):
        report = quarter()
        report['interim_view']['cumulative'].pop()
        cash = reading_summary(report)['cards'][0]
        self.assertNotIn('归母净利润', cash['detail'])
        self.assertIn('现金资本开支', cash['detail'])

    def test_wrong_amount_neighbor_and_ocr_do_not_become_explanations(self):
        wrong = CHANGE_TABLE.replace('17,308,992,235.00', '27,308,992,235.00')
        neighbor = CHANGE_TABLE.replace('主要原因是本期销售收入大幅增\n长带来应收账款相应增加。', '')
        missing_percent = neighbor.replace('88.30%', '不适用')
        non_table = CHANGE_TABLE.replace('变动幅度 主要变动原因', '')
        for text in (wrong, neighbor, missing_percent, non_table):
            with self.subTest(text=text):
                item = next(c for c in reading_summary(quarter(text))['cards'] if c['id'] == 'receivables')
                self.assertFalse(item.get('disclosure'))
                self.assertNotIn(source(3), item['sources'])
        report = quarter()
        report['evidence'][1]['method'] = 'ocr'
        self.assertFalse(next(c for c in reading_summary(report)['cards'] if c['id'] == 'receivables').get('disclosure'))

    def test_margin_uses_existing_scope_and_does_not_invent_product(self):
        report = quarter()
        report['interim_view']['margin_check'] = [{'scope': '单季同比', 'margin': '25.69', 'baseline': '31.74',
            'change': '-6.05', 'cost_share': '74.31', 'previous_cost_share': '68.26', 'contributors': [],
            'sources': [source(7)]}]
        card = next(c for c in reading_summary(report)['cards'] if c['id'] == 'margin')
        self.assertIn('6.05 个百分点', card['detail'])
        self.assertIn('74.31', card['detail'])
        self.assertIn('不能归因', card['limit'])

    def test_margin_improvement_is_reported_when_comparable(self):
        report = quarter()
        report['interim_view']['cumulative'].append(dict(metric('gross_margin', '46.39', previous='40.74',
            yoy='5.65', yoy_sources=[]), unit='%'))
        card = next(c for c in reading_summary(report)['cards'] if c['id'] == 'margin')
        self.assertEqual(card['title'], '毛利率上升')
        self.assertEqual(card['scope'], '前三季度累计同比')
        self.assertIn('5.65 个百分点', card['detail'])

    def test_risky_and_unsupported_data_are_not_guesses(self):
        report = quarter()
        report['interim_view']['risky'] = True
        self.assertEqual(reading_summary(report)['cards'], [])
        self.assertEqual(reading_summary({'id': 'r1'})['status'], 'insufficient')

    def test_annual_uses_verified_bridge_and_two_anchors(self):
        report = {'id': 'r1', 'evidence': [page(146), page(147)], 'bridge': {
            'status': 'balanced', **source(146),
            'total': {'current': '7701234651', 'previous': '640930145.58', **source(147)},
            'net_profit': {'current': '9553276217.15', 'previous': '2837813624.37'}}}
        card = reading_summary(report)['cards'][0]
        self.assertIn('0.81 元', card['detail'])
        self.assertIn('0.23 元', card['detail'])
        self.assertIn('合并净利润', card['detail'])
        self.assertEqual(card['sources'], [source(146), source(147)])
        unverified = deepcopy(report)
        unverified['evidence'][1]['method'] = 'ocr'
        self.assertEqual(reading_summary(unverified)['cards'], [])
