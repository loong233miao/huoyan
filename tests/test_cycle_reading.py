import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from fastapi.testclient import TestClient

from app.cycle_reading import cycle_reading
from app.main import create_app
from test_periodic import H1, report as periodic_report


def annual(year=2025, revenue=('120', '100'), cost=('84', '80'), sales=('120', '100', '20'),
           stock=('18', '10', '80'), product='零件', code='000001'):
    def fact(key, pair):
        return dict(id=key, current=pair[0], previous=pair[1], page=1, evidence_id='table', unit='万元',
                    status='consistent', period=f'{year}年度', previous_period=f'{year-1}年度')

    text = (f'行业分类 项目 单位 {year} 年 {year-1} 年 同比增减\n{product}\n'
            f'销售量 件 {" ".join(sales)}%\n生产量 件 128 100 28%\n库存量 件 {" ".join(stock)}%')
    return {'id': f'r{year}', 'profile': {'code': {'value': code}, 'year': {'value': year}},
            'evidence': [{'id': 'table', 'page': 1, 'text': '合并报表'}, {'id': 'volume', 'page': 2, 'text': text}],
            'diagnosis': {'facts': [fact('revenue', revenue), fact('statement_revenue', revenue), fact('cost', cost),
                                    fact('profit', ('15', '10')), fact('deducted_profit', ('14', '9')),
                                    fact('cashflow', ('7', '11'))]}}


class CycleReadingTests(unittest.TestCase):
    def test_same_stock_growth_different_cash_changes_the_hypothesis(self):
        report = annual()
        stressed = cycle_reading(report)
        report['diagnosis']['facts'][-1]['current'] = '18'
        supported = cycle_reading(report)
        self.assertIn('现金', stressed['watch'])
        self.assertIn('滞销', supported['watch'])
        self.assertNotEqual(stressed['watch'], supported['watch'])
        self.assertNotIn('行业见顶', supported['detail'])
        self.assertIn('供需', next(row['limit'] for row in supported['questions'] if row['id'] == 'cycle'))

    def test_price_and_unit_cost_only_for_matching_product(self):
        report = annual()
        row = dict(name='零件', revenue='1080000', cost='648000', growth='8', cost_growth='-7.43',
                   margin='40', delta='10', report_id='r2025', evidence_id='table', page=1)
        result = cycle_reading(report, products=[row])
        bridge = next(item for item in result['questions'] if item['id'] == 'unit_margin')
        self.assertIn('平均售价约下降 10.00%', bridge['detail'])
        self.assertIn('单位毛利', bridge['detail'])
        self.assertIn('成本', bridge['detail'])
        self.assertIn('结构', bridge['limit'])
        for mismatch in (dict(name='零件及配套'), dict(delta='20'), dict(report_id='old'), dict(revenue='2100000')):
            self.assertNotIn('unit_margin', str(cycle_reading(report, products=[row | mismatch])))

    def test_reassess_prior_cash_shortfall_only_when_balances_tie(self):
        prior = annual(2024, ('100', '80'))
        current = annual(2025, ('200', '100'))
        for report, values in ((prior, [('10', '8'), ('3', '7'), ('20', '10'), ('30', '12')]),
                               (current, [('20', '10'), ('16', '3'), ('25', '20'), ('40', '30')])):
            report['evidence'].pop()
            facts = report['diagnosis']['facts']
            for key, (now, before) in zip(('deducted_profit', 'cashflow', 'receivables', 'inventory'), values):
                facts[:] = [row for row in facts if row['id'] != key]
                facts.append(dict(facts[0], id=key, current=now, previous=before))
        result = cycle_reading(current, [prior])
        self.assertIn('缓解', result['title'])
        self.assertIn('0.30', result['detail'])
        self.assertIn('0.80', result['detail'])
        self.assertIn('上年欠款', result['questions'][0]['limit'])
        self.assertNotIn('缓解', cycle_reading(current)['title'])
        current['diagnosis']['facts'][-1]['current'] = '80'
        self.assertNotIn('缓解', cycle_reading(current, [prior])['title'])
        current['diagnosis']['facts'][-1].update(current='40', previous='31')
        self.assertNotIn('缓解', cycle_reading(current, [prior])['title'])

    def test_reject_unrelated_cash_table_and_incomparable_periods(self):
        report = annual()
        report['evidence'][1]['text'] = ('母公司现金流量表\n经营活动产生的现金流量净额 7 11\n二、投资活动产生的现金流量：\n'
                                         '购建固定资产、无形资产和其他长期资产支付的现金 8 5')
        self.assertNotIn('转负', cycle_reading(report)['title'])
        report['diagnosis']['facts'][0]['disclosed_not_applicable'] = True
        self.assertIsNone(cycle_reading(report))

    def test_upload_and_reload_recompute_without_saving_a_verdict(self):
        with TemporaryDirectory() as tmp, TestClient(create_app(Path(tmp) / 'reports.db', catalog_path=Path(tmp) / 'catalog.db')) as client:
            text = '\n'.join(page['text'] for page in periodic_report('半年度报告', H1)['evidence'])
            uploaded = client.post('/api/reports/upload', files={'file': ('半年报.txt', text.encode())}).json()
            reading = uploaded['cycle_reading']
            self.assertIn('半年累计', reading['scope'])
            self.assertIn('现金', reading['title'])
            self.assertEqual(reading, client.get('/api/reports/' + uploaded['id']).json()['cycle_reading'])

    def test_reconciles_physical_inventory_not_book_value(self):
        result = cycle_reading(annual())
        self.assertIn('8 件', result['detail'])
        self.assertIn('15.0%', result['questions'][0]['detail'])
        self.assertNotIn('正好', cycle_reading(annual(stock=('19', '10', '90')))['detail'])

    def test_horizontal_volume_table_is_bounded_by_headers_and_sections(self):
        report = annual()
        header = '产销量情况分析表\n主要产品 单位 生产量 销售量 库存量\n生产量比上年增减（%）销售量比上年增减（%）库存量比上年增减（%）\n'
        row = '零件 件 108 120 18 8 20 80\n'
        report['evidence'][1]['text'] = header + row + '其他业务\n其他产品 件 112 110 20 12 10 100'
        result = cycle_reading(report)
        self.assertIn('零件', str(result))
        self.assertNotIn('其他产品', str(result))
        for text in (row + header, header + row + row.replace('80', '60'), header + row.replace('件 ', '元 ')):
            report['evidence'][1]['text'] = text
            self.assertNotIn('volume', str(cycle_reading(report)))

    def test_previous_inventory_concern_can_be_reversed(self):
        prior = annual(2024, ('100', '90'), sales=('100', '80', '25'), stock=('10', '5', '100'))
        result = cycle_reading(annual(stock=('8', '10', '-20')), [prior])
        self.assertIn('上年', result['detail'])
        self.assertIn('消化', result['detail'])
        self.assertIn('r2024', [source['report_id'] for source in result['questions'][0]['sources']])
        prior['evidence'][1]['text'] = prior['evidence'][1]['text'].replace('件', '吨')
        self.assertNotIn('r2024', [source['report_id'] for source in cycle_reading(annual(), [prior])['questions'][0]['sources']])

    def test_annual_capex_requires_both_cash_numbers_to_tie(self):
        report = annual()
        report['evidence'].pop()
        text = '经营活动产生的现金流量净额 70,000 110,000\n二、投资活动产生的现金流量：\n购建固定资产、无形资产和其他长\n期资产支付的现金 80,000 50,000'
        report['evidence'].append(dict(id='flow', page=4, text=text))
        result = cycle_reading(report)
        self.assertIn('转负', result['title'])
        self.assertIn('-1.00 万元', result['detail'])
        report['evidence'][-1]['text'] = text.replace('110,000', '120,000')
        self.assertNotIn('转负', cycle_reading(report)['title'])

    def test_equal_growth_different_cycle(self):
        overhang = cycle_reading(annual())
        lean = cycle_reading(annual(stock=('8', '10', '-20')))
        self.assertIn('库存', overhang['title'])
        self.assertIn('去库', lean['title'])
        self.assertNotEqual(lean['watch'], overhang['watch'])
        self.assertIn('80.00%', overhang['questions'][0]['detail'])
        self.assertIn('20.00%', overhang['questions'][0]['detail'])
        self.assertIn('零件', overhang['detail'])
        self.assertIn('现金', overhang['questions'][-1]['detail'])
        for question in overhang['questions']:
            self.assertTrue(question['sources'])
            self.assertTrue(question['limit'])

    def test_gross_bridge_reconciles_and_does_not_infer_price(self):
        result = cycle_reading(annual())
        bridge = next(row for row in result['questions'] if row['id'] == 'economics')
        for number in ('4.00 万元', '12.00 万元', '16.00 万元'):
            self.assertIn(number, bridge['detail'])
        self.assertIn('售价', bridge['limit'])
        self.assertIn('回到上期', bridge['detail'])
        self.assertNotIn('涨价带来', bridge['detail'])

    def test_unusual_profit_beats_an_attractive_volume_story(self):
        report = annual(stock=('8', '10', '-20'))
        report['diagnosis']['facts'][4]['current'] = '7'
        result = cycle_reading(report)
        self.assertIn('扣非', result['title'])
        self.assertIn('7.00 万元', result['detail'])
        self.assertNotIn('处置收益导致', result['detail'])

    def test_prior_must_be_same_issuer_contiguous_and_tie(self):
        report = annual()
        report['evidence'].pop()
        prior = annual(2024, ('100', '125'))
        result = cycle_reading(report, [prior])
        self.assertIn('由降转升', result['title'])
        self.assertIn('r2024', [ref['report_id'] for ref in result['questions'][0]['sources']])
        for candidates in ([annual(2026)], [annual(2024)], [annual(2024, ('100','125'), code='999999')],
                           [prior, dict(prior, id='duplicate')]):
            self.assertNotIn('由降转升', cycle_reading(report, candidates)['title'])

    def test_reject_bad_table_ocr_synthetic_missing_and_mixed_period(self):
        report = annual(stock=('18', '10', '9'))
        self.assertNotIn('零件', str(cycle_reading(report)))
        report = annual()
        report['evidence'][1]['method'] = 'ocr'
        report['diagnosis']['facts'][2]['period'] = '2024年度'
        self.assertNotIn('economics', str(cycle_reading(report)))
        self.assertNotIn('零件', str(cycle_reading(report)))
        report['evidence'][0]['method'] = 'ocr'
        self.assertIsNone(cycle_reading(report))
        self.assertIsNone(cycle_reading(dict(annual(), synthetic=True)))
        self.assertIsNone(cycle_reading({'id':'empty'}))

    def test_single_does_not_mix_with_total_or_use_future_data(self):
        source = [{'report_id':'current', 'evidence_id':'table', 'page':1}]
        def pair(key, now, before):
            return dict(key=key, value=now, previous=before, unit='元', sources=source)
        period = {'year':2026, 'quarter':3, 'code':'000001'}
        view = dict(period, rows=[dict(key='revenue', current='9', yoy_previous='18', unit='元', sources=source)],
                    cumulative=[pair('revenue', '200', '100'), pair('cashflow', '40', '30'),
                                pair('capex','60','20')], balance=[])
        report = {'id':'current', 'interim':period, 'interim_view':view, 'evidence':[{'page':1, 'id':'table','text':'季报'}]}
        result = cycle_reading(report)
        self.assertIn('累计', result['scope'])
        self.assertIn('100.00%', result['detail'])
        self.assertIn('转负', result['title'])
        self.assertIn('-20.00 元', str(result['questions']))
        self.assertNotIn('-50.00%', result['detail'])
        view['risky'] = True
        self.assertIsNone(cycle_reading(report))

    def test_financial_institution_does_not_get_industrial_cycle_diagnosis(self):
        report = annual()
        report['company_brief'] = {'industry': {'value':'商业银行', 'evidence_id':'table', 'page':1}}
        result = cycle_reading(report)
        self.assertIn('息差', str(result))
        self.assertNotIn('库存', str(result))
