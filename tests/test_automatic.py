import unittest

from app.automatic import beijing_rows


class BeijingAnnualTableTest(unittest.TestCase):
    def test_beijing_split_cash_label_and_omitted_growth(self):
        pages = [{'id': 'p11', 'page': 11, 'text': '二、营运情况\n单位：元\n'
                  '2023年 2022年 本年比上年增减% 2021年\n'
                  '经营活动产生的现金流量净 857,697.42 50,189,913.65 -10,712,233.65\n'},
                 {'id': 'p12', 'page': 12, 'text': '12 / 187\n\n额\n应收账款周转率 10.11 8.26 - 10.62'}]
        targets = (('cashflow', '经营活动产生的现金流量净额'),)
        rows = list(beijing_rows({'evidence': pages}, targets))
        row = rows[0]['cashflow'][0]
        self.assertEqual((row['current'], row['previous'], row['actual_growth'], row['continuation_page']),
                         ('857697.42', '50189913.65', None, 12))
        pages[1]['page'] = 13
        self.assertFalse(list(beijing_rows({'evidence': pages}, targets)))

    def test_profitability_and_operations_have_independent_headers(self):
        pages = [
            {'id': 'p11', 'page': 11, 'text': '第三节 会计数据和财务指标\n一、盈利能力\n单位：元\n'
                '2025年 2024年 本年比上年增减% 2023年\n营业收入 600.00 500.00 20.00% 480.00\n'
                '归属于上市公司股东的净利润 40.00 20.00 100.00% 30.00\n'},
            {'id': 'p12', 'page': 12, 'text': '二、营运情况\n单位：元\n'
                '2025年末 2024年末 本年末比上年末增减% 2023年末\n'
                '2025年 2024年 本年比上年增减% 2023年\n'
                '经营活动产生的现金流量净额 75.00 50.00 50.00% 11.00\n'},
        ]
        targets = (('revenue', '营业收入'), ('profit', '归属于上市公司股东的净利润'),
                   ('cashflow', '经营活动产生的现金流量净额'))
        tables = list(beijing_rows({'evidence': pages}, targets))
        self.assertEqual([(k, v[0]['page'], v[0]['current']) for table in tables for k, v in table.items()],
                         [('revenue', 11, '600.00'), ('profit', 11, '40.00'), ('cashflow', 12, '75.00')])
        pages[1]['text'] = pages[1]['text'].replace('75.00 50.00 50.00% 11.00', '75.00 50.00 50.00% 11.00 38.00')
        self.assertFalse(any('cashflow' in t for t in beijing_rows({'evidence': pages}, targets)))

from app.automatic import analyze_automatically


def report(text, **updates):
    return {"name": "任意文件名", "source_type": "pdf", "evidence": [
        {"id": "p19", "page": 19, "section": "页内原文", "text": text}], **updates}


TEXT = """甲乙股份有限公司 2025年年度报告全文
五、主要会计数据和财务指标
公司是否需追溯调整或重述以前年度会计数据 □是 ☑否
2025年 2024年 本年比上年增减 2023年
营业收入（元） 12,000.00 10,000.00 20.00% 9,000.00
归属于上市公司股东的净利润（元） 600.00 500.00 30.00% 400.00
经营活动产生的现金流量净额（元） 400.00 800.00 -50.00% 700.00
基本每股收益（元/股） 1.20 1.00 20.00% 0.90
"""

SH_HEADER = """七、近三年主要会计数据和财务指标
(一) 主要会计数据
单位：元.币种：人民币
主要会计数据 2025年 2024年 本期比上年同期增减(%) 2023年
"""
SH_ROWS = """营业收入 12,000.00 10,000.00 20.00 9,000.00
扣除与主营业务无关的业务收入和不具备商业实质的收入后的
营业收入 11,000.00 9,500.00 15.79 8,500.00
归属于上市公司股东的净利润 600.00 -500.00 不适用 400.00
经营活动产生的现金流量净额 400.00 800.00 - 50.00 700.00
2025年末 2024年末 本期末比上年同期末增减(%) 2023年末
"""


class ShanghaiTableTest(unittest.TestCase):
    def test_extra_header_label_keeps_adjusted_column_and_currency_guard(self):
        header = SH_HEADER.replace('人民币', '人民币\n主要财务指标')
        text = header + '调整后 调整前 调整后 调整前\n营业收入 90.00 100.00 80.00 -10.00 85.00 81.00\n'
        item = analyze_automatically(report(text))['items'][0]
        self.assertEqual((item['previous'], item['baseline'], item['status']), ('100.00', '调整后', 'consistent'))
        for replacement in ('美元', '人民币其他说明'):
            self.assertEqual(analyze_automatically(report(text.replace('人民币', replacement)))['extracted_count'], 0)

    def test_table_wide_unit_percent_column_and_not_applicable(self):
        a = analyze_automatically(report(SH_HEADER + SH_ROWS))
        self.assertEqual(a['extracted_count'], 3)
        revenue, profit, cash = a['items']
        self.assertEqual((revenue['current'], revenue['unit'], revenue['stated_growth']), ('12000.00', '元', '20.00'))
        self.assertEqual((profit['previous'], profit['stated_growth'], profit['actual_growth']), ('-500.00', None, None))
        self.assertEqual(cash['status'], 'consistent')

    def test_adjusted_column_follows_header_not_previous_parser_layout(self):
        for columns, extras in [('调整后 调整前', '9,000.00'),
                                ('调整后 调整前 调整后 调整前', '9,000.00 8,000.00')]:
            with self.subTest(columns=columns):
                a = analyze_automatically(report(SH_HEADER + columns + '\n' +
                    f'营业收入 12,000.00 10,000.00 8,000.00 20.00 {extras}\n'))
                item = a['items'][0]
                self.assertEqual((item['previous'], item['baseline'], item['status']), ('10000.00', '调整后', 'consistent'))

    def test_disclosed_not_applicable_with_positive_base_does_not_invent_growth(self):
        a = analyze_automatically(report(SH_HEADER + '营业收入 -2.00 1.00 不适用 0.00\n'))
        row = a['items'][0]
        self.assertEqual((row['current'], row['previous'], row['actual_growth']), ('-2.00', '1.00', None))

    def test_unused_third_year_typo_does_not_change_the_used_amounts(self):
        text = SH_HEADER + '调整后 调整前 调整后 调整前\n营业收入 12,000.00 10,000.00 8,000.00 20.00 661,852.602.53 8,000.00\n'
        row = analyze_automatically(report(text))['items'][0]
        self.assertEqual((row['current'], row['previous'], row['actual_growth']), ('12000.00', '10000.00', '20.00'))
        row = analyze_automatically(report(text.replace('10,000.00', '661,852.602.53')))['items'][0]
        self.assertIsNone(row['current'])

    def test_adjacent_page_header_and_split_row(self):
        current = SH_HEADER + '营业收入 12,000.00 10,000.00 20.00 9,000.00\n归属于上\n市公司股 600.00 500.00 20.00 400.00'
        next_page = '甲乙股份有限公司2025 年年度报告\n20 / 99\n东的净利\n润\n经营活动产生的现金流量净额 400.00 800.00 -50.00 700.00\n'
        r = report(current)
        r['evidence'].append({'id': 'p20', 'page': 20, 'section': '页内原文', 'text': next_page})
        a = analyze_automatically(r)
        self.assertEqual(a['extracted_count'], 3)
        self.assertEqual((a['items'][1]['page'], a['items'][1]['continuation_page'], a['items'][2]['page']), (19, 20, 20))
        self.assertIn(a['items'][1]['quote'], current)
        self.assertIn(a['items'][2]['quote'], next_page)
        r['evidence'][1]['page'] = 21
        self.assertEqual(analyze_automatically(r)['extracted_count'], 1)

    def test_no_guessing_foreign_currency_unknown_columns_or_non_table_rows(self):
        for header in (SH_HEADER.replace('人民币', '美元'), SH_HEADER.replace('单位：元.币种：人民币\n',''),
                       SH_HEADER + '调整前 调整前\n'):
            self.assertEqual(analyze_automatically(report(header + SH_ROWS))['extracted_count'], 0)
        a = analyze_automatically(report(SH_HEADER + SH_ROWS.split('归属于上市')[0] +
                  '(二) 主要财务指标\n归属于上市公司股东的净利润 600.00 500.00 20.00 400.00\n'))
        self.assertEqual(a['extracted_count'], 1)


class AutomaticTest(unittest.TestCase):
    def test_three_metrics_without_human_input(self):
        result = analyze_automatically(report(TEXT))
        self.assertEqual(result['status'], 'complete')
        self.assertEqual([r['status'] for r in result['items']], ['consistent', 'mismatch', 'consistent'])
        self.assertEqual(result['items'][0]['current'], '12000.00')
        self.assertEqual(result['items'][0]['actual_growth'], '20.00')
        self.assertEqual(result['items'][0]['page'], 19)
        self.assertIn(result['items'][0]['quote'], TEXT)
        self.assertFalse(result['human_confirmed'])
        self.assertFalse(result['whole_document_checked'])

    def test_wrapped_labels_and_numbers_and_adjusted_columns(self):
        text = TEXT.replace('2025年 2024年 本年比上年增减 2023年',
                            '2025年 2024年 本年比上年增减 2023年\n调整前 调整后 调整后 调整前 调整后')
        text = text.replace('12,000.00 10,000.00 20.00% 9,000.00', '12,00\n0.0\n0 8,000.00 10,000.00 20.00% 9,000.00 9,000.00')
        result = analyze_automatically(report(text))
        item = result['items'][0]
        self.assertEqual(item['current'], '12000.00')
        self.assertEqual(item['previous'], '10000.00')
        self.assertEqual(item['status'], 'consistent')
        self.assertEqual(item['baseline'], '调整后')
        self.assertIn(item['quote'], text)

    def test_negative_baseline_is_not_mismatch(self):
        result = analyze_automatically(report(TEXT.replace('400.00 800.00 -50.00%', '400.00 -800.00 150.00%')))
        self.assertEqual(result['items'][2]['status'], 'insufficient')
        self.assertIsNone(result['items'][2]['actual_growth'])
        self.assertIn('基期', result['items'][2]['reason'])

    def test_dash_and_blank_growth_keep_amounts_without_guessing_a_percentage(self):
        text = TEXT.replace('400.00 800.00 -50.00%', '400.00 -800.00 -')
        item = analyze_automatically(report(text))['items'][2]
        self.assertEqual((item['current'], item['previous'], item['actual_growth']), ('400.00', '-800.00', None))
        self.assertTrue(item['disclosed_not_applicable'])
        adjusted = TEXT.replace('2023年\n营业收入', '2023年\n调整前 调整后 调整后 调整前 调整后\n营业收入')
        adjusted = adjusted.replace('600.00 500.00 30.00% 400.00', '600.00 -480.00 -500.00\n\n-400.00 -401.00')
        item = analyze_automatically(report(adjusted))['items'][1]
        self.assertEqual((item['current'], item['previous'], item['actual_growth']), ('600.00', '-500.00', None))
        self.assertIsNone(analyze_automatically(report(adjusted.replace('-500.00', '500.00')))['items'][1]['current'])

    def test_shenzhen_cash_row_on_adjacent_page(self):
        current, cash = TEXT.split('经营活动产生的现金流量净额', 1)
        current += '归属于上市公司股东的扣除非经常性损益的净利润 400.00 500.00 -20.00% 100.00'
        continued = '甲乙股份有限公司 2025年年度报告全文\n20\n（元）\n经营活动产生的现金流量净额' + cash
        continued += '2025年末 2024年末 本年末比上年末增减 2023年末\n'
        r = report(current)
        r['evidence'].append({'page': 20, 'id': 'p20', 'text': continued})
        item = analyze_automatically(r)['items'][2]
        self.assertEqual((item['current'], item['page'], item['actual_growth']), ('400.00', 20, '-50.00'))
        self.assertIn(item['quote'], continued)
        r['evidence'][1]['page'] = 21
        self.assertIsNone(analyze_automatically(r)['items'][2]['current'])

    def test_missing_unit_and_values_do_not_become_zero(self):
        result = analyze_automatically(report(TEXT.replace('营业收入（元）', '营业收入').replace('600.00 500.00', '600.00 --')))
        self.assertEqual(result['items'][0]['status'], 'insufficient')
        self.assertEqual(result['items'][1]['status'], 'insufficient')
        self.assertIsNone(result['items'][1]['previous'])

    def test_no_table_still_outputs_explanation(self):
        result = analyze_automatically(report('营业收入很多，净利润很好。'))
        self.assertEqual(result['status'], 'unsupported')
        self.assertEqual(len(result['items']), 3)
        self.assertTrue(all(item['current'] is None for item in result['items']))

    def test_conflicting_tables_abstain(self):
        r = report(TEXT)
        r['evidence'].append({'id': 'p20', 'page': 20, 'section': '另一个表', 'text': TEXT.replace('12,000.00', '15,000.00')})
        self.assertEqual(analyze_automatically(r)['items'][0]['status'], 'insufficient')

    def test_year_order_and_foreign_currency_not_guessed(self):
        for text in (TEXT.replace('2025年 2024年', '2024年 2025年'), TEXT.replace('（元）', '（美元）')):
            self.assertEqual(analyze_automatically(report(text))['decided_count'], 0)

    def test_moved_page_and_changed_filename_do_not_change_values(self):
        r = report(TEXT, name='完全不同的公司')
        r['evidence'][0].update(id='p80', page=80)
        item = analyze_automatically(r)['items'][0]
        self.assertEqual(item['current'], '12000.00')
        self.assertEqual(item['page'], 80)

    def test_unknown_adjustment_header_does_not_guess_columns(self):
        text = TEXT.replace('营业收入（元）', '调整后 调整前 营业收入（元）')
        self.assertEqual(analyze_automatically(report(text))['status'], 'unsupported')


if __name__ == '__main__':
    unittest.main()
