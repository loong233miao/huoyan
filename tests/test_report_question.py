import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from app.report_question import answer_report, retrieve_question


TEXT = '毛利率下降是因为哪个产品所以下降了呢'


class Model:
    def __init__(self, make):
        self.make = make

    def chat(self, system, user, **kwargs):
        self.request = json.loads(user)
        return json.dumps(self.make(self.request), ensure_ascii=False)


class ReportQuestionTest(unittest.TestCase):
    def setUp(self):
        self.report = {'id': 'current', 'name': '2026 Q3', 'evidence': [
            {'id': 'p2', 'page': 2, 'text': '利润表：本期收入增长。'},
            {'id': 'p7', 'page': 7, 'text': '本期营业成本上升，原材料价格有所波动。'},
            {'id': 'p8', 'page': 8, 'text': '担保和股东情况。'},
            {'id': 'p9', 'page': 9, 'text': '合并财务报表的公司毛利率相关信息。', 'method': 'ocr'},
        ], 'interim_view': {'quarter': 3, 'year': 2026, 'margin_check': [
            {'scope': '单季同比', 'baseline': '31.74', 'margin': '25.69', 'change': '-6.05',
             'previous_cost_share': '68.26', 'cost_share': '74.31', 'contributors': [],
             'sources': [{'report_id': 'current', 'page': 7, 'evidence_id': 'p7'}]},
            {'scope': '前三季度累计同比', 'baseline': '30.89', 'margin': '27.92', 'change': '-2.97', 'contributors': []},
        ], 'product_reference': {'period': '2026 年半年报', 'products': [{'name': '产品甲'}]}}}

    def test_scope_first_and_no_speculative_product_attribution(self):
        model = Model(lambda p: {'findings': [{'answer': '毛利率下滑是产品甲造成的。', 'source_id': 's1', 'quote': p['sources'][0]['text']}]})
        result = answer_report(self.report, TEXT, model)
        self.assertEqual(model.request['question'], TEXT)
        self.assertEqual(result['status'], 'no_evidence')
        self.assertIn('不能确认是哪个产品', result['conclusion'])
        self.assertIn('6.05 个百分点', result['conclusion'])
        self.assertNotIn('产品甲', json.dumps(result, ensure_ascii=False))
        self.assertIn('半年报', result['conclusion'])

    def test_fulltext_not_ocr_and_prefers_matching_page(self):
        result = retrieve_question(self.report, TEXT)
        self.assertEqual(result[0]['page'], 7)
        self.assertNotIn(9, [r['page'] for r in result])

    def test_margin_shows_model_interpretation_with_verified_quote(self):
        def response(p):
            hit = p['sources'][0]
            return {'findings': [
                {'answer': '产品甲是毛利率下滑的主因。', 'source_id': hit['id'], 'quote': hit['text']},
                {'answer': '毛利率下降 9 个百分点。', 'source_id': hit['id'], 'quote': hit['text']},
                {'answer': '成本占收入的比重上升，但整体成本数据不能区分售价、成本和产品结构的各自影响。',
                 'source_id': hit['id'], 'quote': hit['text']},
            ]}
        r = answer_report(self.report, TEXT, Model(response))
        self.assertEqual(r['status'], 'answered')
        self.assertEqual(r['findings'], [{
            'answer': '成本占收入的比重上升，但整体成本数据不能区分售价、成本和产品结构的各自影响。',
            'source': {'report_id': 'current', 'page': 7, 'evidence_id': 'p7',
                       'quote': '本期营业成本上升，原材料价格有所波动。'},
        }])
        self.assertIn('不能确认是哪个产品', r['conclusion'])

    def test_checks_question_premise_when_margin_actually_rose(self):
        view = self.report['interim_view']
        view['margin_check'] = []
        view['rows'] = [{'key': 'gross_margin', 'label': '毛利率', 'unit': '%', 'current': '31.74', 'yoy_previous': '25.69', 'yoy': '6.05',
                         'sources': [{'report_id': 'current', 'page': 7, 'evidence_id': 'p7'}]}]
        r = answer_report(self.report, TEXT, Model(lambda _: {'findings': []}))
        self.assertIn('上升 6.05 个百分点', r['conclusion'])
        self.assertIn('没有下降', r['conclusion'])

    def test_general_question_rejects_invented_quotes_and_numbers(self):
        def response(p):
            hit = p['sources'][0]
            return {'findings': [{'answer': '成本暴涨 83%。', 'source_id': hit['id'], 'quote': hit['text']},
                                 {'answer': '成本暴涨。', 'source_id': hit['id'], 'quote': '财报里没有的引文。'},
                                 {'answer': '原文披露营业成本上升。', 'source_id': hit['id'], 'quote': hit['text']}]}
        r = answer_report(self.report, '营业成本情况怎么样', Model(response))
        self.assertEqual([x['answer'] for x in r['findings']], ['原文披露营业成本上升。'])
        self.assertEqual(r['findings'][0]['source']['page'], 7)

    def test_http_requires_consent_passes_full_sentence_and_does_not_fake_failure(self):
        from app.main import create_app
        model = Model(lambda p: {'findings': [{'answer': '原文披露本期营业成本上升。', 'source_id': p['sources'][0]['id'],
                                                'quote': '本期营业成本上升，原材料价格有所波动。'}]})
        model.enabled = True
        with tempfile.TemporaryDirectory() as tmp, patch('app.main.LLM.from_env', return_value=model):
            root = Path(tmp)
            with TestClient(create_app(root / 'reports.db', catalog_path=root / 'catalog.db')) as client:
                rid = client.post('/api/reports/upload', files={'file': ('report.txt', '本期营业成本上升，原材料价格有所波动。'.encode())}).json()['id']
                url = f'/api/reports/{rid}/question'
                self.assertEqual(client.post(url, json={'text': TEXT, 'consent': False}).status_code, 422)
                self.assertFalse(hasattr(model, 'request'))
                result = client.post(url, json={'text': '营业成本为什么变了呢', 'consent': True}).json()
                self.assertEqual(result['findings'][0]['source']['report_id'], rid)
                self.assertEqual(model.request['question'], '营业成本为什么变了呢')
                with patch.object(model, 'chat', side_effect=TimeoutError('raw provider message')):
                    response = client.post(url, json={'text': TEXT, 'consent': True}).json()
                self.assertEqual(response, {'status': 'model_failed', 'question': TEXT})
