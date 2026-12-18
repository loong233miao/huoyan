import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from fastapi.testclient import TestClient

from app.main import create_app
from app.periodic import assess, extract, headline, product_signals


def report(kind, table, rid='r1', code='002685'):
    return {'id': rid, 'name': f'公司2026年{kind}', 'evidence': [
        {'id': 'p1', 'page': 1, 'text': f'证券代码：{code} 证券简称：华东重机 公告编号：2026-01\n2026年{kind}'},
        {'id': 'p2', 'page': 2, 'text': '主要会计数据和财务指标\n' + table}]}


Q3 = ('本报告期 本报告期比上年同期增减 年初至报告期末 年初至报告期末比上年同期增减\n'
      '营业收入（元） 80.00 -10.00% 290.00 15.00%\n'
      '归属于上市公司股东的净利润（元） 8.00 -20.00% 40.00 10.00%\n'
      '经营活动产生的现金流量净额（元） — — 20.00 5.00%')
H1 = ('本报告期 上年同期 本报告期比上年同期增减\n营业收入（元） 210.00 180.00 16.67%\n'
      '归属于上市公司股东的净利润（元） 32.00 30.00 6.67%\n'
      '经营活动产生的现金流量净额（元） -5.00 -6.00 16.67%')
Q1 = H1.replace('210.00', '110.00').replace('32.00', '12.00').replace('-5.00', '-12.00')


def third_quarter_with_statement():
    table = Q3.replace('40.00 10.00%', '40.00 25.00%')
    current = report('第三季度报告', table + '\n基本每股收益\n2、合并年初到报告期末利润表\n单位：元\n'
                     '项目 本期发生额 上期发生额\n其中：营业收入 290.00 252.17')
    current['evidence'].append({'id': 'p3', 'page': 3, 'text': '（二）按所有权归属分类\n'
                                '1.归属于母公司股东的净利润\n（净亏损以“－”号填列） 40.00 32.00\n2.少数股东损益 3.00 2.00'})
    return current


class PeriodicTest(unittest.TestCase):
    def test_trends_do_not_infer_missing_amounts_or_mix_periods(self):
        from app.periodic import missing_trend_bases, trend_bases
        current = report('第三季度报告', Q3.replace('80.00 -10.00%', '80.00 -20.00%').replace('290.00 15.00%', '290.00 45.00%'))
        view = assess(current, [])
        prior = extract(report('第三季度报告', Q3.replace('80.00 -10.00%', '100.00 不适用').replace('290.00 15.00%', '200.00 不适用'), 'prior'))
        prior['year'] -= 1
        result = trend_bases(view, prior)
        self.assertEqual(result['rows']['revenue']['value'], '100.00')
        self.assertEqual(result['cumulative']['revenue']['value'], '200.00')
        self.assertNotIn('profit', result['rows'])
        self.assertIsNone(view['cumulative'][0]['previous'])
        for change in ({'year': 2024}, {'quarter': 1}, {'code': '000001'}, {'risky': True}, {'half_year': True}):
            with self.subTest(change=change):
                self.assertEqual(trend_bases(view, prior | change)['cumulative'], {})
        self.assertFalse(missing_trend_bases(view | {'risky': True}))
        view['cumulative'][0]['previous'] = '199.00'
        self.assertEqual(trend_bases(view, prior)['rows'], {})
        view['cumulative'][0].update(previous=None, yoy_na=True)
        self.assertNotIn('revenue', trend_bases(view, prior)['cumulative'])

    def test_deducted_profit_uses_verified_quarters_including_split_label(self):
        current = report('第三季度报告', Q3 + '\n归属于上市公司股东的扣除非经常性损益的净利润（元） 12.00 20.00% 40.00 25.00%')
        annual = {'id': 'annual', 'profile': {'code': {'value': '002685'}, 'year': {'value': '2025'}},
                  'diagnosis': {'facts': [{'id': 'deducted_profit', 'current': '50.00', 'period': '2025年度', 'unit': '元', 'status': 'consistent'}]},
                  'evidence': [{'id': 'p8', 'page': 8, 'text': '分季度主要财务指标\n单位：元\n项目 第一季度 第二季度 第三季度 第四季度\n'
                                '归属于上市公司股东 9.00 13.00 10.00 18.00'},
                               {'id': 'p9', 'page': 9, 'text': '测试股份有限公司 2025 年年度报告全文\n- 9 -\n的扣除非经常性损益\n的净利润\n经营活动产生的现金'}]}

        def amounts():
            view = assess(current, [], annuals=[annual])
            return [next(row for row in view[section] if row['key'] == 'deducted_profit') for section in ('rows', 'cumulative')]

        single, total = amounts()
        self.assertEqual((single['yoy_previous'], total['previous']), ('10.00', '32.00'))
        self.assertEqual([ref['page'] for ref in total['sources']], [2, 8, 9])
        current['evidence'][1]['text'] = current['evidence'][1]['text'].replace('12.00 20.00%', '12.00 30.00%')
        self.assertIsNone(amounts()[0]['yoy_previous'])
        self.assertIsNone(amounts()[1]['previous'])
        current['evidence'][1]['text'] = current['evidence'][1]['text'].replace('12.00 30.00%', '12.00 20.00%')
        annual['evidence'][1]['page'] = 10
        self.assertIsNone(amounts()[1]['previous'])
        annual['evidence'][0]['text'] = annual['evidence'][0]['text'].replace('股东 ', '股东的扣除非经常性损益的净利润 ')
        self.assertEqual(amounts()[1]['previous'], '32.00')
        annual['diagnosis']['facts'][0]['current'] = '51.00'
        self.assertIsNone(amounts()[1]['previous'])

    def test_consolidated_profit_comparison_keeps_both_pages_and_separate_periods(self):
        current = third_quarter_with_statement()
        view = assess(current, [])
        profit = next(row for row in view['cumulative'] if row['key'] == 'profit')
        self.assertEqual((profit['value'], profit['previous'], profit['yoy']), ('40.00', '32.00', '25.00'))
        self.assertEqual([ref['page'] for ref in profit['sources']], [2, 3])
        self.assertIsNone(next(row for row in view['rows'] if row['key'] == 'profit')['yoy_previous'])
        half = report('半年度报告', H1.replace('30.00 6.67%', '22.00 45.45%'), 'half')
        single = next(row for row in assess(current, [half])['rows'] if row['key'] == 'profit')
        self.assertEqual((single['current'], single['yoy_previous']), ('8.00', '10.00'))
        self.assertEqual([ref['report_id'] for ref in single['yoy_previous_sources']], ['r1', 'r1', 'half'])
        conflict = assess(current, [report('半年度报告', H1, 'half')])
        self.assertIsNone(next(row for row in conflict['rows'] if row['key'] == 'profit')['yoy_previous'])

    def test_no_profit_backfill_from_wrong_or_conflicting_statement(self):
        for before, after in [('合并年初到报告期末', '母公司年初到报告期末'), ('合并年初到报告期末', '合并本报告期'),
                              ('290.00 252.17', '291.00 252.17'), ('40.00 32.00', '41.00 32.00'),
                              ('40.00 32.00', '40.00 31.00'), ('40.00 25.00%', '40.00 不适用'),
                              ('归属于母公司股东的净利润', '净利润'), ('40.00 32.00', '40.00 32.00\n归属于母公司股东的净利润 40.00 33.00')]:
            with self.subTest(after=after):
                current = third_quarter_with_statement()
                for page in current['evidence']:
                    page['text'] = page['text'].replace(before, after)
                profit = extract(current)['cumulative']['profit']
                self.assertEqual(profit['value'], '40.00')
                self.assertIsNone(profit['previous'])

    def test_single_quarter_from_reconciled_prior_annual_only(self):
        current = third_quarter_with_statement()
        annual = {'id': 'prior', 'profile': {'code': {'value': '002685'}, 'year': {'value': '2025'}},
                  'diagnosis': {'facts': [{'id': 'profit', 'current': '50.00', 'period': '2025年度', 'unit': '元', 'status': 'consistent'}]},
                  'evidence': [{'id': 'p8', 'page': 8, 'text': '六、分季度主要财务指标\n单位：元\n项 目 第一季度 第二季度 第三季度 第四季度\n'
                                '归属于上市公司股东\n的净利润 9.00 13.00 10.00 18.00'}]}

        def comparison(*reports):
            view = assess(current, [], annuals=reports)
            return next(row for row in view['rows'] if row['key'] == 'profit')

        profit = comparison(annual, annual | {'id': 'copy'})
        self.assertEqual(profit['yoy_previous'], '10.00')
        self.assertEqual(profit['yoy_previous_sources'][0]['page'], 8)
        for changes in [{'synthetic': True}, {'profile': {'code': {'value': '000001'}, 'year': {'value': '2025'}}},
                        {'profile': {'code': {'value': '002685'}, 'year': {'value': '2024'}}}, {'diagnosis': None}]:
            self.assertIsNone(comparison(annual | changes)['yoy_previous'])
        changed = annual['evidence'][0]
        for values in ('9.00 13.00 10.00 17.00', '9.00 12.00 10.00 19.00', '9.00 12.00 11.00 18.00'):
            other = annual | {'evidence': [changed | {'text': changed['text'].replace('9.00 13.00 10.00 18.00', values)}]}
            self.assertIsNone(comparison(other)['yoy_previous'])
        self.assertIsNone(comparison(annual, other)['yoy_previous'])

    def test_explicit_not_applicable_is_not_backfilled(self):
        table = H1.replace('16.67%', '不适用', 1)
        doc = report('半年度报告', table)
        self.assertIsNone(assess(doc, [])['cumulative'][0]['yoy'])
        from app.periodic import headline
        self.assertIsNone(headline(extract(doc))['revenue_yoy'])

    def test_restated_q1_shows_disclosed_comparison_but_does_not_invent_rates(self):
        from app.periodic import headline
        table = ('公司是否需追溯调整或重述以前年度会计数据\n☑是 □否\n'
                 '本报告期\n上年同期 本报告期比上年同期增 减（%）\n调整前 调整后 调整后\n'
                 '营业收入（元） 100.00 83.00 80.00 25.00%\n'
                 '归属于上市公司股东的净利润\n（元） -20.00 -3.00 -5.00 不适用\n基本每股收益')
        r = report('第一季度报告', table)
        item = extract(r)
        self.assertTrue(item['risky'])
        self.assertEqual(item['cumulative']['revenue']['previous'], '80.00')
        self.assertEqual(headline(item), {'basis': '单季', 'revenue': '100.00', 'revenue_yoy': '25.00', 'profit_yoy': None})
        self.assertIsNone(assess(r, [])['rows'][0]['qoq'])

    def test_group_does_not_mix_quarter_and_cumulative_numbers(self):
        doc = report('第三季度报告', Q3.replace('-20.00%', '—'))
        view = assess(doc, [])
        group = next(card for card in view['reading'] if card['id'] == 'growth')
        self.assertEqual({r['scope'] for r in group['facts']}, {'年初至期末'})

    def test_headline_recovers_comparable_yoy_from_existing_amounts(self):
        from app.periodic import headline
        item = extract(report('第一季度报告', Q1))
        item['cumulative']['revenue']['yoy'] = None
        item['cumulative']['profit']['yoy'] = None
        self.assertEqual(headline(item), {'basis': '单季', 'revenue': '110.00', 'revenue_yoy': '-38.89', 'profit_yoy': '-60.00'})
        item['risky'] = True
        self.assertIsNone(headline(item)['revenue_yoy'])

    def test_key_reading_has_amounts_and_original_page_ids(self):
        view = assess(report('第三季度报告', Q3), [report('半年度报告', H1, 'h'), report('第一季度报告', Q1, 'q1')])
        growth = next(card for card in view['reading'] if card['id'] == 'growth')
        self.assertEqual(growth['facts'][0]['current'], '80.00')
        self.assertEqual(growth['facts'][0]['prior'], '100.00')
        self.assertEqual(growth['facts'][0]['qoq'], '-20.00')
        self.assertEqual(growth['facts'][0]['sources'][0]['evidence_id'], 'p2')

    def test_margin_card_quantifies_gap_without_mixing_scopes(self):
        from app.periodic import reading_cards

        def margin(key, current, qoq=None, yoy=None):
            return {'key': key, 'value': current, 'current': current, 'qoq': qoq, 'yoy': yoy}

        single = [margin('gross_margin', '23.33', '0.61'), margin('net_margin', '3.87', '-5.94')]
        totals = [margin('gross_margin', '22.88', yoy='-4.21')]
        card, = reading_cards(single, totals, [], False, 2)
        self.assertEqual({row['scope'] for row in card['facts']}, {'单季'})
        text = ' '.join(card['notes'])
        self.assertNotIn('累计毛利率', text)
        self.assertIn('扩大 6.55 个百分点', text)
        self.assertIn('不能仅凭这两个比率', text)

    def test_dated_tables_keep_reported_single_and_cumulative_columns_separate(self):
        table = ('2026年7-9月 2025年7-9月 同比变动（%） 2026年1-9月 2025年1-9月 同比变动（%）\n'
                 '营业收入（人民币百万元） 150 200 (25.0) 450 400 12.5\n'
                 '归属于母公司股东的净利润（人民币百万元） 3 4 (25.0) 9 8 12.5\n'
                 '经营活动产生的现金流量净额（人民币百万元） 不适用 不适用 不适用 10 5 100.0')
        data = report('第三季度报告', table)
        data['evidence'][1]['text'] = data['evidence'][1]['text'].replace('数据和', '数据及')
        item = extract(data)
        self.assertEqual((item['direct']['revenue']['value'], item['direct']['revenue']['yoy']), ('150000000.00', '-25.00'))
        self.assertEqual(item['cumulative']['profit']['previous'], '8000000.00')
        self.assertNotIn('cashflow', item['direct'])

    def test_thousand_yuan_integer_amounts_and_header_percentages(self):
        data = report('第三季度报告', '单位：千元 币种：人民币\n项目 本报告期 本报告期比上年同期增减变动幅度(%) '
                      '年初至报告期末 年初至报告期末比上年同期增减变动幅度(%)\n'
                      '营业收入 1,205 20.5 3,300 10\n归属于上市公司股东的净\n利润 125 25 225 12.5\n'
                      '归属于上市公司股东的扣\n除非经常性损益的净利润 110 10 210 5\n'
                      '经营活动产生的现金流量\n净额 不适用 不适用 240 20.0\n基本每股收益')
        data['evidence'].append({'id': 'p3', 'page': 3, 'text': '本报告期末 上年度末 本报告期末比上年度末增减变动幅度(%)\n'
                                 '总资产 6,600 6,000 10\n归属于上市公司股东的所\n有者权益 3,300 3,000 10\n'
                                 '合并资产负债表\n单位：千元 币种：人民币 审计类型：未经审计\n项目 2026年9月30日 2025年12月31日\n'
                                 '存货 800 600\n资产总计 6,600 6,000\n负债合计 3,300 3,000\n'
                                 '合并利润表\n单位：千元 币种：人民币\n项目 2026年前三季度（1-9月） 2025年前三季度（1-9月）\n'
                                 '其中：营业收入 3,300 3,000\n其中：营业成本 2,000 1,800\n'
                                 '1.归属于母公司股东的净利润\n（净亏损以“-”号填列） 225 200\n'
                                 '合并现金流量表\n单位：千元 币种：人民币\n项目 2026年1—9月 2025年1—9月\n'
                                 '经营活动产生的现金流量净额 240 200\n购建固定资产、无形资产和其他长期资产支付的现金 50 40'})
        period = extract(data)
        self.assertEqual(headline(period), {'basis': '单季', 'revenue': '1205000.00', 'revenue_yoy': '20.50', 'profit_yoy': '25.00'})
        self.assertNotIn('cashflow', period['direct'])
        self.assertEqual(period['direct']['deducted_profit']['value'], '110000.00')
        total = period['cumulative']
        self.assertEqual(total['revenue']['previous'], '3000000.00')
        self.assertEqual(total['profit']['previous'], '200000.00')
        self.assertEqual([src['page'] for src in total['profit']['sources']], [2, 3])
        self.assertEqual(total['cashflow']['value'], '240000.00')
        self.assertEqual(total['capex']['value'], '50000.00')
        self.assertEqual(period['balance']['inventory']['previous'], '600000.00')
        self.assertEqual(period['balance']['equity']['value'], '3300000.00')

    def test_compact_amounts_require_valid_unit_currency_and_grouping(self):
        table = '单位：千元 币种：人民币\n项目 本报告期 上年同期 本报告期比上年同期增减(%)\n营业收入 1,200 1,000 20.0'
        for bad in (table.replace('人民币', '美元'), table.replace('千元', '千美元'), table.replace('1,200', '1,20'),
                    table.replace('1,200', '1.200'), table.replace('1,200', '1,200 10'), table.replace('(%)', '')):
            with self.subTest(table=bad):
                self.assertNotIn('revenue', extract(report('第一季度报告', bad))['cumulative'])
        first = extract(report('第一季度报告', table))
        self.assertEqual(headline(first)['revenue'], '1200000.00')
        half = extract(report('半年度报告', table.replace('千元', '百万元')))
        self.assertEqual(headline(half)['revenue'], '1200000000.00')

    def test_shanghai_table_unit_header_and_continuation(self):
        r = report('第三季度报告', '')
        r['evidence'][0]['text'] = '证券代码：600519 证券简称：贵州茅台\n贵州茅台酒股份有限公司\n2026 年第三季度报告'
        r['evidence'][1]['text'] = ('主要会计数据和财务指标\n单位：元 币种：人民币\n项目 本报告期 本报告期比上年同期增减变动幅度(%) '
                                  '年初至报告期末 年初至报告期末比上年同期增减变动幅度(%)\n'
                                  '营业收入 80.00 8.00 290.00 15.00\n归属于上市公司股东的\n净利润 8.00 2.00 40.00 10.00')
        r['evidence'].append({'id':'p3','page':3,'text':'贵州茅台酒股份有限公司 2026 年第三季度报告\n3 / 12\n经营活动产生的现金流\n量净额 不适用 不适用 20.00 5.00\n基本每股收益'})
        item = extract(r)
        self.assertEqual((item['code'], item['name']), ('600519', '贵州茅台'))
        self.assertEqual(item['direct']['revenue']['yoy'], '8.00')
        self.assertEqual(item['cumulative']['cashflow']['sources'][0]['page'], 3)

    def test_uploaded_interim_stays_out_of_annual_analysis_and_updates_on_reload(self):
        with TemporaryDirectory() as tmp, TestClient(create_app(Path(tmp) / 'reports.db', catalog_path=Path(tmp) / 'catalog.db')) as c:
            def upload(suffix, rows):
                data = '\n'.join(e['text'] for e in report(suffix, rows)['evidence'])
                response = c.post('/api/reports/upload', files={'file': (suffix + '.txt', data.encode())})
                self.assertEqual(response.status_code, 200)
                return response.json()
            q3 = upload('第三季度报告', Q3)
            self.assertIsNone(q3['diagnosis'])
            self.assertEqual(q3['listing_risk']['period'], '2026 年前三季度')
            self.assertEqual(q3['listing_risk']['financial_status'], 'no_signal_in_checked_fields')
            self.assertIsNone(q3['interim_view']['rows'][0]['qoq'])
            card = next(x for x in c.get('/api/reports').json() if x['id'] == q3['id'])['interim']['headline']
            self.assertEqual((card['basis'], card['revenue'], card['revenue_yoy'], card['profit_yoy']), ('单季', '80.00', '-10.00', '-20.00'))
            self.assertNotIn('evidence', card)
            upload('第一季度报告', Q1)
            h1 = upload('半年度报告', H1)
            card = next(x for x in c.get('/api/reports').json() if x['id'] == h1['id'])['interim']['headline']
            self.assertEqual((card['basis'], card['revenue']), ('半年累计', '210.00'))
            refreshed = c.get('/api/reports/' + q3['id']).json()
            self.assertEqual(refreshed['interim_view']['rows'][0]['qoq'], '-20.00')
            self.assertEqual(c.get('/api/reports/' + q3['id'] + '/export?format=json').json()['interim_view']['rows'][0]['qoq'], '-20.00')

    def test_same_company_adjacent_periods_and_cash_sign(self):
        current = report('第三季度报告', Q3)
        h = report('半年度报告', H1, 'h')
        q1 = report('第一季度报告', Q1, 'q1')
        view = assess(current, [h, q1])
        revenue = next(x for x in view['rows'] if x['key'] == 'revenue')
        self.assertEqual((revenue['current'], revenue['prior'], revenue['qoq']), ('80.00', '100.00', '-20.00'))
        self.assertEqual([r['report_id'] for r in revenue['prior_sources']], ['h', 'q1'])
        cash = next(x for x in view['rows'] if x['key'] == 'cashflow')
        self.assertEqual((cash['current'], cash['prior']), ('25.00', '7.00'))
        self.assertIn('不等于', view['note'])

    def test_one_report_is_not_enough_to_claim_qoq(self):
        current = report('第三季度报告', Q3)
        view = assess(current, [report('半年度报告', H1, 'other', '300308')])
        self.assertEqual(view['rows'][0]['current'], '80.00')
        self.assertEqual(view['rows'][0]['yoy'], '-10.00')
        self.assertIsNone(view['rows'][0]['qoq'])
        self.assertIsNone(view['rows'][0]['prior'])

    def test_cumulative_conflict_blocks_metric_qoq(self):
        view = assess(report('第三季度报告', Q3.replace('290.00', '292.00')),
                      [report('半年度报告', H1, 'h'), report('第一季度报告', Q1, 'q1')])
        self.assertIsNone(view['rows'][0]['qoq'])
        self.assertIn('不一致', view['rows'][0]['note'])

    def test_quarter_type_does_not_come_from_filename(self):
        self.assertIsNone(extract({'name': '2026年第三季度报告', 'evidence': []}))

    def test_conflicting_prior_versions_cannot_be_used_for_subtraction(self):
        versions = [report('半年度报告', H1, 'h'), report('半年度报告', H1.replace('210.00', '200.00'), 'h2')]
        rows = assess(report('第三季度报告', Q3), versions + [report('第一季度报告', Q1, 'q1')])['rows']
        self.assertIsNone(rows[0]['qoq'])

    def test_foreign_currency_is_not_normalized_to_yuan(self):
        other = report('第三季度报告', '币种：港币\n' + Q3)
        self.assertFalse(assess(other, [])['rows'])

    def test_cover_reference_is_not_the_reporting_period(self):
        data = report('第三季度报告', Q3)
        data['evidence'][0]['text'] = '关于2025年第一季度报告的更正说明见附注。\n' + data['evidence'][0]['text']
        self.assertEqual(extract(data)['year'], 2026)

    def test_standalone_peer_code_does_not_authorize_pairing(self):
        h = report('半年度报告', H1, 'h')
        h['evidence'][0]['text'] = '甲公司\n2026年半年度报告'
        h['evidence'][1]['text'] += '\n可比公司资料\n证券代码：002685'
        result = assess(report('第三季度报告', Q3), [h, report('第一季度报告', Q1, 'q1')])
        self.assertIsNone(result['rows'][0]['qoq'])

    def test_parent_ytd_cost_never_enters_consolidated_margin(self):
        a = report('第三季度报告', Q3)
        a['evidence'][1]['text'] += ('\n基本每股收益\n合并年初到报告期末利润表\n单位：元\n营业收入 290.00 200.00\n'
                                    '营业成本（元） 190.00 150.00\n母公司年初至报告期末利润表\n单位：元\n营业收入 290.00 180.00\n营业成本 75.00 50.00')
        self.assertNotIn('cost', extract(a)['cumulative'])

    def test_conflicting_revenue_cannot_be_used_in_margin(self):
        a = report('第三季度报告', Q3.replace('290.00', '292.00'))
        self.assertNotIn('net_margin', {r['key'] for r in assess(a, [report('半年度报告', H1, 'h')])['rows']})

    def test_scope_change_preserves_direct_amount_but_blocks_comparison(self):
        a = report('第三季度报告', Q3)
        a['evidence'][1]['text'] += '\n本报告期合并范围发生变化，半年报经营现金流按新口径重述。'
        result = assess(a, [report('半年度报告', H1, 'h'), report('第一季度报告', Q1, 'q1')])
        self.assertEqual([(r['key'],r['current'],r['qoq']) for r in result['rows'] if r['key'] in ('revenue','cashflow')], [('revenue','80.00',None)])

    def test_product_table_only_names_products_not_industries(self):
        data = report('半年度报告', H1 + '\n单位：元\n营业收入 营业成本 毛利率 营业收入比上年同期增减 营业成本比上年同期增减 毛利率比上年同期增减\n'
                      '分行业\n行业甲 100.00 75.00 25.00% 2.00% 5.00% -3.00%\n'
                      '分产品\n装备产品 100.00 80.00 20.00% 2.00% 6.00% -4.00%\n'
                      '产品乙 100.00 70.00 30.00% 10.00% 4.00% 2.00%\n'
                      '分地区\n海外 100.00 75.00 25.00% 2.00% 5.00% -3.00%')
        self.assertEqual([(r['name'], r['page']) for r in product_signals(data)], [('装备产品', 2)])

    def test_standard_quarter_heading_and_double_dash_cash_cells(self):
        for suffix in ('三季度报告', '第三季度报告'):
            with self.subTest(suffix=suffix):
                q3 = report(suffix, Q3.replace('— —', '-- --'))
                view = assess(q3, [report('半年度报告', H1, 'h'), report('一季度报告', Q1, 'q')])
                cash = next(r for r in view['rows'] if r['key'] == 'cashflow')
                self.assertEqual((cash['current'], cash['prior']), ('25.00', '7.00'))

    def test_cash_flow_can_cross_validate_profit_and_estimate_fcf(self):
        def statement(label, cash, outflow):
            return (f'\n基本每股收益\n合并{label}现金流量表\n单位：元\n项目 本期发生额 上期发生额\n'
                    f'经营活动产生的现金流量净额 {cash} 5.00\n'
                    f'购建固定资产、无形资产和其他长\n期资产支付的现金 {outflow} 2.00')

        q3 = report('第三季度报告', Q3 + statement('年初到报告期末', '20.00', '30.00'))
        h1 = report('半年度报告', H1 + statement('', '-5.00', '2.00').replace('-5.00 5.00', '-5.00 -6.00'), 'h')
        result = assess(q3, [h1])
        self.assertEqual({r['key']: r['current'] for r in result['rows']}['free_cashflow'], '-3.00')
        self.assertIn('自由现金流', ' '.join(result['insights']))

    def test_cash_flow_rejects_wrong_scope_and_bad_tie_out(self):
        q3 = report('第三季度报告', Q3 + '\n基本每股收益\n合并年初到报告期末现金流量表\n单位：元\n'
                    '项目 本期发生额 上期发生额\n经营活动产生的现金流量净额 21.00 5.00\n'
                    '购建固定资产、无形资产和其他长期资产支付的现金 30.00 2.00\n'
                    '母公司年初到报告期末现金流量表\n单位：元\n项目 本期发生额 上期发生额\n'
                    '经营活动产生的现金流量净额 20.00 5.00\n购建固定资产、无形资产和其他长期资产支付的现金 9.00 2.00')
        self.assertNotIn('capex', extract(q3)['cumulative'])

    def test_disclosed_product_structure_includes_growing_products_and_share(self):
        h1 = report('半年度报告', H1 + '\n单位：元\n营业收入 营业成本 毛利率 营业收入比上年同期增减 营业成本比上年同期增减 毛利率比上年同期增减\n'
                    '分产品或服务\n光通信模\n块 140.00 98.00 30.00% 25.00% 23.00% 2.00%\n'
                    '配件 40.00 32.00 20.00% 2.00% 6.00% -4.00%\n'
                    '分地区\n境外 100.00 75.00 25.00% 2.00% 5.00% -3.00%')
        rows = assess(h1, [])['products']
        self.assertEqual([(r['name'], r['share'], r['delta']) for r in rows],
                         [('光通信模块', '66.67', '2.00'), ('配件', '19.05', '-4.00')])

    def test_balance_compares_period_end_with_previous_year_end_not_prior_quarter(self):
        q3 = report('第三季度报告', Q3 + '\n基本每股收益\n本报告期末 上年度末 本报告期末比上年度末增减\n总资产（元） 200.00 150.00 33.33%\n'
                    '合并资产负债表\n2026年09月30日\n单位：元\n项目 期末余额 期初余额\n'
                    '货币资金 51.00 60.00\n应收账款 32.00 21.00\n资产总计 200.00 150.00\n负债合计 100.00 60.00')
        rows = {r['key']: r for r in assess(q3, [])['balance']}
        self.assertEqual((rows['leverage']['value'], rows['leverage']['previous']), ('50.00', '40.00'))
        self.assertEqual(rows['money']['previous'], '60.00')
        q3['evidence'][1]['text'] = q3['evidence'][1]['text'].replace('200.00 150.00\n负债', '199.00 150.00\n负债')
        self.assertFalse(assess(q3, [])['balance'])

    def test_profit_up_cash_down_and_no_unsupported_attribution(self):
        current = report('第三季度报告', Q3.replace('8.00 -20.00% 40.00', '24.00 10.00% 56.00').replace('20.00 5.00%', '-3.00 5.00%'))
        view = assess(current, [report('半年度报告', H1, 'h'), report('第一季度报告', Q1, 'q')])
        self.assertIn('利润上升，但经营现金流回落', ' '.join(view['insights']))
        self.assertFalse(view['products'])

    def test_cumulative_gross_margin_change_is_percentage_points_and_not_qoq(self):
        h1 = report('半年度报告', H1 + '\n基本每股收益\n合并利润表\n单位：元\n'
                    '项目 本期发生额 上期发生额\n营业收入 210.00 180.00\n营业成本 147.00 108.00')
        data = assess(h1, [])
        self.assertEqual(next(r for r in data['cumulative'] if r['key'] == 'gross_margin')['yoy'], '-10.00')
        self.assertNotIn('gross_margin', {r['key'] for r in data['rows']})
        self.assertIn('累计毛利率下降', ' '.join(data['insights']))

    def test_negative_qoq_base_still_reports_absolute_recovery_and_derived_yoy(self):
        q1 = report('第一季度报告', Q1.replace('180.00', '100.00').replace('30.00', '10.00').replace('-6.00', '1.00'), 'q')
        h1 = report('半年度报告', H1, 'h')
        cash = next(r for r in assess(h1, [q1])['rows'] if r['key'] == 'cashflow')
        self.assertEqual((cash['current'], cash['prior'], cash['qoq'], cash['delta']), ('7.00', '-12.00', None, '19.00'))
        rev = next(r for r in assess(h1, [q1])['rows'] if r['key'] == 'revenue')
        self.assertEqual((rev['yoy'], rev['yoy_basis']), ('25.00', 'calculated'))

    def test_product_attribution_requires_reconciled_full_product_scope(self):
        table = ('\n单位：元\n营业收入 营业成本 毛利率 营业收入比上年同期增减 营业成本比上年同期增减 毛利率比上年同期增减\n'
                 '分产品\n装备 100.00 80.00 20.00% 0.00% 33.33% -20.00%\n'
                 '配件 100.00 60.00 40.00% 0.00% 0.00% 0.00%')
        base = H1.replace('210.00 180.00 16.67%', '200.00 200.00 0.00%') + (
            '\n基本每股收益\n合并利润表\n单位：元\n项目 本期发生额 上期发生额\n'
            '营业收入 200.00 200.00\n营业成本 140.00 120.00')
        view = assess(report('半年度报告', base + table), [])
        self.assertEqual([(r['name'], r['impact']) for r in view['product_attribution']], [('装备', '-10.00')])
        self.assertFalse(assess(report('半年度报告', base + table.split('\n配件')[0]), [])['product_attribution'])

    def test_q3_yoy_drop_is_explicit_and_half_year_rows_are_only_context(self):
        header = ('\n单位：元\n营业收入 营业成本 毛利率 营业收入比上年同期增减 营业成本比上年同期增减 毛利率比上年同期增减\n'
                  '分产品\n装备\n（配套）\n100.\n00\n80.\n00 20.00% 0.00% 33.33% -20.00%\n'
                  '分产品与服务\n')
        h = report('半年度报告', H1 + '\n基本每股收益\n合并利润表\n单位：元\n项目 本期发生额 上期发生额\n'
                   '营业收入 210.00 180.00\n营业成本 147.00 108.00' + header, 'h')
        q = report('第三季度报告', Q3 + '\n基本每股收益\n合并年初到报告期末利润表\n单位：元\n'
                   '项目 本期发生额 上期发生额\n营业收入 290.00 280.00\n营业成本 211.00 168.00')
        view = assess(q, [h])
        self.assertEqual(view['margin_check'][0]['scope'], '单季同比')
        self.assertEqual(view['margin_check'][0]['change'], '-20.00')
        self.assertFalse(view['margin_check'][0]['contributors'])
        self.assertEqual(view['product_reference']['products'][0]['name'], '装备（配套）')
        self.assertEqual(view['product_reference']['products'][0]['report_id'], 'h')


if __name__ == '__main__':
    unittest.main()
