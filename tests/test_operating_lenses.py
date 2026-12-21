import unittest

from app.cycle_reading import cycle_reading
from app.analyst import pack_key
from app.investment_context import operating_case, case_from_reading
from test_cycle_reading import annual


def add(report, **pairs):
    facts = report['diagnosis']['facts']
    for key, (now, old) in pairs.items():
        facts[:] = [row for row in facts if row['id'] != key]
        facts.append(dict(facts[0], id=key, current=str(now), previous=str(old)))
    return report


def cash_report(payable):
    report = add(annual(), cashflow=(20, 10), total_profit=(15, 10))
    report['evidence'].append(dict(id='supplement', page=3, text='现金流量表补充资料'))

    def line(key, now, old):
        return dict(id=key, current=str(now * 10000), previous=str(old * 10000), evidence_id='supplement', page=3)

    report['bridge'] = dict(unit='元', status='balanced', checks=[dict(ok=True)] * 3, total=line('total', 20, 10),
                            rows=[line('net_profit', 15, 10), line('payables', payable, 2),
                                  line('receivables', 7 - payable, 0), line('inventory', -2, -2)])
    return report


def cards(report, older=()):
    return {row['id']: row for row in cycle_reading(report, older)['questions']}


class OperatingLensTests(unittest.TestCase):
    def test_ledger_requires_original_and_balanced_bridge_and_flags_conflicts(self):
        from app.cycle_reading import evidence_ledger
        report = cash_report(3)
        report['disclosure'] = {'id': 'doc'}
        public = dict(revenue=200, profit=150000, cash=200000, core=140000, same_document=True)
        rows = {row['key']: row for row in evidence_ledger(report, public)}
        self.assertEqual(rows['cashflow']['grade'], 'A')
        self.assertTrue(rows['revenue']['conflict'])
        self.assertEqual(rows['revenue']['grade'], '?')
        self.assertEqual(rows['profit']['grade'], 'B')
        report['bridge']['checks'][0] = {'ok': False}
        self.assertEqual(evidence_ledger(report, public)[-1]['grade'], 'B')
        report['evidence'][0]['method'] = 'ocr'
        self.assertEqual(evidence_ledger(report, public)[-1]['grade'], 'C')
        self.assertEqual(evidence_ledger(report)[-1]['grade'], '?')
        self.assertFalse(evidence_ledger(report | {'synthetic': True}, public))

    def test_prior_is_distinct_and_changes_the_cached_analysis(self):
        current = add(annual(), inventory=(30, 10), receivables=(14, 10))
        prior = add(annual(2024, ('100', '90'), ('80', '76')), inventory=(10, 10), receivables=(10, 10))
        prior['evidence'][0]['page'] = 9
        for row in prior['diagnosis']['facts']:
            row['page'] = 9
        fresh = case_from_reading(current['id'], cycle_reading(current, [prior]))
        turn = next(item for item in fresh['checks'] if '周转天数' in item['result'])
        self.assertEqual(turn['prior_pages'], [9])
        self.assertEqual(turn['pages'], [1])
        self.assertNotIn(prior['id'], str(fresh))
        self.assertNotEqual(pack_key({}, fresh), pack_key({}, operating_case(current)))
        altered = add(prior, inventory=(10, 6))
        changed = case_from_reading(current['id'], cycle_reading(current, [altered]))
        self.assertNotEqual(pack_key({}, fresh), pack_key({}, changed))

    def test_same_cash_different_counterfactual_changes_the_lead(self):
        fragile, strong = cash_report(14), cash_report(5)
        weak = cycle_reading(fragile)
        self.assertIn('应付', weak['title'])
        self.assertIn('8.00 万元', weak['detail'])
        self.assertIn('应付', weak['watch'])
        self.assertIn('库存', cycle_reading(strong)['title'])
        self.assertIn('17.00 万元', cycle_reading(strong)['detail'])
        self.assertIn('8 件', cycle_reading(strong)['detail'])
        self.assertIn('供应商', cards(strong)['settlement']['limit'])
        self.assertIn('30.0%', cards(strong)['settlement']['detail'])
        self.assertIn('8.00 万元', str(operating_case(fragile)))
        self.assertIn(3, [source['page'] for source in weak['questions'][0]['sources']])
        self.assertNotIn('拖欠供应商', weak['detail'])
        self.assertIn('20.00 万元', weak['detail'])
        self.assertIn('应付', cycle_reading(strong)['watch'])
        self.assertIn('还不能', cycle_reading(strong)['watch'])

    def test_inconsistent_bridge_never_changes_the_verdict(self):
        for issue in ('total', 'profit', 'payables', 'ocr', 'checks', 'duplicate', 'unit'):
            report = cash_report(14)
            bridge = report['bridge']
            if issue == 'ocr':
                report['evidence'][-1]['method'] = 'ocr'
            elif issue == 'checks':
                bridge['checks'] = []
            elif issue == 'unit':
                bridge['unit'] = '万元'
            elif issue == 'duplicate':
                bridge['rows'].append(bridge['rows'][1])
            elif issue == 'total':
                bridge['total']['previous'] = '3'
            elif issue == 'profit':
                add(report, total_profit=(15, 9))
            else:
                bridge['rows'][1]['current'] = '9'
            self.assertNotIn('settlement', cards(report), issue)

    def test_margin_gain_consumed_by_cost_of_selling(self):
        report = add(annual(), selling=(25, 5), administrative=(3, 3), research=(2, 2), financial=(-2, -1))
        report['evidence'].pop()
        decision = cycle_reading(report)
        self.assertIn('费用', decision['title'])
        self.assertIn('销售费用', decision['detail'])
        self.assertIn('减少 3.00 万元', decision['detail'])
        self.assertIn('2.50 个百分点', cards(report)['expenses']['detail'])
        self.assertIn('毛利减四费将同比增加 17.00 万元', cards(report)['expenses']['detail'])
        self.assertIn('营业利润', cards(report)['expenses']['limit'])
        add(report, selling=(6, 5))
        self.assertNotIn('费用', cycle_reading(report)['title'])
        report['diagnosis']['facts'][-1]['period'] = '2024年度'
        self.assertNotIn('expenses', cards(report))
        add(report, selling=(25, 5), statement_revenue=(121, 100))
        self.assertNotIn('expenses', cards(report))

    def test_less_spending_is_not_proof_of_a_recovery(self):
        report = add(annual(cost=('104', '80')), selling=(1, 9), administrative=(3, 3), research=(2, 2), financial=(-2, -1))
        question = cards(report)['expenses']
        self.assertIn('销售费用', question['detail'])
        self.assertIn('若销售费用与上年相同', question['detail'])
        self.assertIn('减少 3.00 万元', question['detail'])
        self.assertIn('减少 3.00 万元', cycle_reading(report)['detail'])
        self.assertNotIn('需求恢复', question['detail'])

    def test_average_turnover_needs_three_matched_balance_dates(self):
        current = add(annual(), inventory=(30, 10), receivables=(14, 10))
        prior = add(annual(2024, ('100', '90'), ('80', '76')), inventory=(10, 10), receivables=(10, 10))
        turn = cards(current, [prior])['turnover']
        self.assertIn('45.6 天', turn['detail'])
        self.assertIn('86.9 天', turn['detail'])
        self.assertIn('36.5 天', turn['detail'])
        self.assertIn('期后', turn['limit'])
        self.assertEqual({source['report_id'] for source in turn['sources']}, {'r2024', 'r2025'})
        self.assertNotIn('turnover', cards(current, [prior, dict(prior, id='duplicate')]))
        add(prior, inventory=(11, 10), receivables=(11, 10))
        self.assertNotIn('turnover', cards(current, [prior]))

    def test_ending_balances_and_average_turnover_can_disagree(self):
        current = add(annual(2025, ('150', '100'), ('120', '80')), inventory=(28, 20), receivables=(28, 20),
                      cashflow=(16, 3), deducted_profit=(20, 10))
        prior = add(annual(2024, ('100', '90'), ('80', '72')), inventory=(20, 5), receivables=(20, 5),
                    cashflow=(3, 2), deducted_profit=(10, 8))
        result = cycle_reading(current, [prior])
        self.assertIn('周转', result['title'])
        self.assertNotIn('有所缓解', result['title'])
        self.assertIn('期后', result['watch'])
        add(current, revenue=(250, 100), statement_revenue=(250, 100), cost=(200, 80))
        result = cycle_reading(current, [prior])
        self.assertIn('缓解', result['title'])
        self.assertIn('周转', result['detail'])
        self.assertIn('0.80 倍', result['detail'])

    def test_return_decomposition_requires_verified_consolidated_balances(self):
        report = add(annual(), equity=(60, 40), receivables=(20, 10), inventory=(15, 10))
        sheet = ('合并资产负债表\n2025年12月31日\n单位：万元\n项目 期末余额 期初余额\n'
                 '应收账款 20.00 10.00\n存货 15.00 10.00\n资产总计 120.00 80.00\n负债合计 60.00 40.00')
        report['evidence'].append(dict(id='sheet', page=4, text=sheet))
        decomposition = cards(report)['returns']
        for value in ('12.50%', '1.20', '2.00', '30.00%'):
            self.assertIn(value, decomposition['detail'])
        self.assertIn('加权', decomposition['limit'])
        self.assertIn('资产周转不变', decomposition['detail'])
        report['evidence'][-1]['text'] = sheet.replace('120.00 80.00', '240.00 160.00')
        slower = cards(report)['returns']['detail']
        self.assertIn('30.00%', slower)
        self.assertIn('0.60 次', slower)
        self.assertIn('4.00 倍', slower)
        for changed in (sheet.replace('合并', '母公司'), sheet.replace('20.00 10.00', '25.00 10.00'),
                        sheet.replace('2025', '2024'), sheet.replace('万元', '美元')):
            report['evidence'][-1]['text'] = changed
            self.assertNotIn('returns', cards(report))

    def test_same_cash_deficit_different_investment_paths(self):
        source = [{'report_id': 'q', 'evidence_id': 'ytd', 'page': 1}]
        period = dict(year=2026, quarter=3, code='000001')
        def read(cash, spend):
            pairs = [('revenue', 120, 100), ('cashflow', cash, 30), ('capex', spend, 20)]
            rows = [dict(key=key, value=str(now), previous=str(old), unit='元', sources=source) for key, now, old in pairs]
            return cycle_reading(dict(id='q', interim=period, evidence=[dict(id='ytd', page=1, text='合并现金流量表')],
                                      interim_view=dict(period, cumulative=rows, rows=[])))
        spending, operating = read(40, 60), read(10, 30)
        self.assertIn('20.00 元', spending['questions'][0]['detail'])
        self.assertIn('投入', spending['watch'])
        self.assertIn('回款', operating['watch'])
        self.assertNotEqual(spending['watch'], operating['watch'])
        self.assertIn('仍有缺口', operating['detail'])
        self.assertIn('累计', spending['scope'])
        saving = read(15, 10)
        self.assertIn('支出下降', saving['title'])
        self.assertNotIn('仍有缺口', saving['detail'].split('若')[0])

    def test_financial_and_risky_reports_stay_out(self):
        report = cash_report(14)
        report['company_brief'] = {'industry': dict(value='商业银行', evidence_id='table', page=1)}
        self.assertEqual(list(cards(report)), ['finance'])
        self.assertIsNone(cycle_reading(dict(report, synthetic=True)))
