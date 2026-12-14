import unittest

from app.narrative import explanations, brief, questions


def fact(fid, current, previous, page=7):
    return {'id': fid, 'label': fid, 'current': current, 'previous': previous, 'unit': '元', 'page': page, 'evidence_id': f'p{page}'}


def report(pages=None, receivables=('355', '100'), cards=None):
    pages = pages or [
        (23, '应收账款 2,538,533,232. 43 20.69% 715,139,103.21 11.10% 9.59%主要系报告期营业收入大幅增长，\n账期内应收货款增加。\n'
             '存货 4,132,067,244. 34 33.69% 963,348,198.68 主要系报告期营业收入大幅增长，公司综合考虑在手及预期订单和备货周期，报告期备货增加。'),
        (19, '研发费用 403,168,623.60 133,774,501.55 201.38% 主要系报告期内薪酬及股份支付费 用增加。\n'
             '财务费用 -179,316,633.66 -108,243,948.94 -65.66% 主要系报告期内汇兑收益增加。'),
        (15, '本报告期内公司主要产品的产量、销量、毛利率较上年同期增加主要系本报告期市场需求增加，且生产效率提高促进毛利率提升。'),
    ]
    return {
        'id': 'r', 'name': '新易盛_300502_2024年年度报告', 'pages': 184,
        'profile': {'short_name': {'value': '新易盛'}, 'year': {'value': '2024'}, 'code': {'value': '300502'}},
        'evidence': [{'id': f'p{p}', 'page': p, 'section': '原文', 'text': t} for p, t in pages],
        'diagnosis': {
            'facts': [fact('revenue', '279', '100'), fact('profit', '412', '100'), fact('receivables', *receivables, page=80),
                      fact('inventory', '429', '100', page=81), fact('research', '301', '100', page=87),
                      fact('financial', '-179', '-108', page=87), fact('cashflow', '64', '100'),
                      fact('deducted_profit', None, None)],
            'indicators': [{'id': 'gross_margin', 'current': '44.72', 'previous': '30.99', 'change_pp': '13.73'}],
            'cards': cards if cards is not None else [
                {'id': 'cash', 'title': '利润含金量', 'status': 'attention', 'conclusion': 'x'},
                {'id': 'receivables', 'title': '回款观察', 'status': 'attention', 'conclusion': 'x'},
                {'id': 'inventory', 'title': '库存观察', 'status': 'attention', 'conclusion': 'x'},
                {'id': 'margin', 'title': '盈利结构', 'status': 'observed', 'conclusion': 'x'}],
            'attention_count': 3, 'decided_count': 6},
        'bridge': {'status': 'balanced', 'page': 146, 'evidence_id': 'p146',
                   'net_profit': {'current': '2837813624.37', 'previous': '1000000000'},
                   'total': {'current': '640930145.58', 'previous': '1810000000'}},
    }


class ExplanationTest(unittest.TestCase):
    def test_extracts_management_reasons_with_pages(self):
        ex = {e['id']: e for e in explanations(report())}
        self.assertIn('receivables', ex)
        self.assertEqual(ex['receivables']['page'], 23)
        self.assertIn('账期内应收货款增加', ex['receivables']['reason'], 'line breaks inside the reason are joined')
        self.assertEqual(ex['research']['page'], 19)
        self.assertIn('股份支付费用增加', ex['research']['reason'])

    def test_revenue_attribution_that_does_not_cover_the_gap_is_partial(self):
        ex = {e['id']: e for e in explanations(report())}
        # receivables +255% vs revenue +179%: "because revenue grew" explains only part of it.
        self.assertEqual(ex['receivables']['verdict'], 'partial')
        self.assertIn('76.00', ex['receivables']['detail'])
        self.assertEqual(ex['inventory']['verdict'], 'partial')

    def test_revenue_attribution_in_step_is_consistent(self):
        ex = {e['id']: e for e in explanations(report(receivables=('285', '100')))}
        self.assertEqual(ex['receivables']['verdict'], 'consistent')

    def test_direction_checks_for_expenses_margin_and_fx(self):
        ex = {e['id']: e for e in explanations(report())}
        self.assertEqual(ex['research']['verdict'], 'consistent')
        self.assertEqual(ex['gross_margin']['verdict'], 'consistent')
        self.assertEqual(ex['financial']['verdict'], 'consistent', 'fx gains make financial expense more negative')

    def test_direction_conflict_is_reported(self):
        r = report()
        r['diagnosis']['indicators'][0].update(current='25.00', change_pp='-5.99')
        ex = {e['id']: e for e in explanations(r)}
        self.assertEqual(ex['gross_margin']['verdict'], 'contradicted')

    def test_no_explanation_text_means_nothing_invented(self):
        r = report(pages=[(5, '公司简介，没有变动说明。')])
        self.assertEqual(explanations(r), [])


class BriefTest(unittest.TestCase):
    def test_every_sentence_has_a_provenance_tag_and_no_market_call(self):
        b = brief(report(), explanations(report()))
        tags = {s['tag'] for s in b['sentences']}
        self.assertTrue(tags <= {'原文', '计算', '规则', '缺失'})
        text = ' '.join(s['text'] for s in b['sentences'])
        self.assertIn('0.23', text, 'cash per profit from the reconciled bridge')
        self.assertIn('利润含金量', text)
        self.assertIn('扣非', text, 'missing facts are said out loud')
        self.assertNotRegex(text + b['headline'], '股价|买入|卖出|见顶|周期末期')
        self.assertTrue(b['headline'])

    def test_brief_without_diagnosis_is_empty_not_invented(self):
        self.assertEqual(brief({'name': 'x'}, [])['sentences'], [])


class QuestionTest(unittest.TestCase):
    def test_questions_cite_numbers_and_skip_resolved_topics(self):
        r = report()
        qs = questions(r, explanations(r))
        text = ' '.join(q['question'] + q['basis'] for q in qs)
        self.assertIn('应收', text)
        self.assertIn('0.23', text)
        self.assertTrue(all(q['basis'] for q in qs))
        self.assertNotRegex(text, '股价|目标价')
        self.assertFalse(any(q['topic'] == 'margin' for q in qs), 'untriggered topics produce no question')

    def test_no_attention_no_gap_no_questions(self):
        r = report(receivables=('285', '100'), cards=[{'id': 'margin', 'title': '盈利结构', 'status': 'observed', 'conclusion': 'x'}])
        r['bridge'] = {}
        qs = [q for q in questions(r, explanations(r)) if q['topic'] != 'inventory']
        self.assertEqual(qs, [])


if __name__ == '__main__':
    unittest.main()
