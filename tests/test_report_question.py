import json
import os
import threading
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from fastapi.testclient import TestClient

from app.report_question import answer_report, retrieve_question
from app.question_research import checked_readings, question_research, reading_methods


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

    def test_growth_slowdown_needs_three_matching_annual_amounts(self):
        fact = {'id': 'profit', 'label': '归母净利润', 'period': '2025年度', 'page': 4, 'evidence_id': 'p4',
                'baseline': '表内比较期', 'current': '150', 'previous': '100', 'status': 'consistent',
                'quote': '归母净利润 150 100 50.00% 40'}
        report = {'id': 'annual', 'diagnosis': {'facts': [fact]}}
        check = checked_readings(report, '利润增长，增速放缓？')[0]
        self.assertIn('150.00% 变为本年的 50.00%，增速放缓', check['text'])
        self.assertEqual(check['sources'][0]['page'], 4)
        for invalid in ('150 100 50% 0', '150 100 60% 40', '170 100 50% 40', '150 100 50% (40)', '150 100 50%'):
            fact['quote'] = invalid
            self.assertEqual(checked_readings(report, '利润增速'), [])

    def test_private_method_selection_and_guest_isolation(self):
        with tempfile.TemporaryDirectory() as tmp, patch('app.question_research.READING', Path(tmp)):
            self.assertEqual(reading_methods({}, '回款'), [])
            (Path(tmp) / '航哥逐篇研读.md').write_text('|01|回款质量|比较应收增速|留意账期变化|\n|02|煤电|观察现金|成本变化|', encoding='utf-8')
            (Path(tmp) / '多来源方法卡.md').write_text('1. **现金判断** 示例作者 123456。区分应付账款与经营现金。关注付款节奏。', encoding='utf-8')
            cards = reading_methods({}, '现金与回款')
            self.assertEqual({card['title'] for card in cards}, {'现金判断', '回款质量'})
            self.assertNotIn('示例作者', str(cards))
            self.assertNotIn('123456', str(cards))
            with patch('app.question_research.reading_methods') as read:
                out = question_research(self.report, '回款', Mock(), local=False)
                read.assert_not_called()
                self.assertEqual(out['methods'], [])
                self.assertEqual(out['public']['status'], 'not_available')

    def test_research_references_distinguish_report_calculation_and_announcement(self):
        check = {'id': 'c1', 'scope': '单季', 'title': '经营现金', 'text': '经营现金流净额实际增长了 10%。',
                 'sources': [{'report_id': 'current', 'page': 2, 'evidence_id': 'p2'}]}
        announcement = {'title': '业绩预告', 'date': '2026-10-28', 'id': 'a1', 'page': 2,
                        'url': 'https://static.cninfo.com.cn/finalpage/2026-10-28/1234.pdf', 'excerpt': '后续订单交付仍存在不确定性。'}
        research = Mock(return_value={'checks': [check], 'methods': [{'title': '资金去向', 'test': '私有方法摘要'}],
                                      'public': {'status': 'partial', 'sources': [announcement, {'id': 'a2', 'title': '仅有标题'}]}})
        def response(pack):
            self.assertNotIn('sources', pack['checks'][0])
            self.assertIn('私有方法摘要', str(pack['methods']))
            item = pack['sources'][0]
            return {'findings': [
                {'section': '核心判断', 'answer': '报告显示收入增长。', 'source_id': item['id'], 'quote': item['text']},
                {'section': '反证与替代解释', 'answer': '单期增长不足以判断行业周期。', 'source_id': item['id'], 'quote': item['text']},
                {'section': '经营机制', 'answer': '经营现金增长 10%，还需要看回款。', 'source_id': 'c1', 'quote': check['text']},
                {'answer': '交付风险还在。', 'source_id': 'a1', 'quote': announcement['excerpt']},
                {'answer': '不得采用标题。', 'source_id': 'a2', 'quote': announcement['excerpt']},
                {'answer': '回款增长 80%。', 'source_id': 'c1', 'quote': check['text']},
                {'answer': '股价将下跌。', 'source_id': item['id'], 'quote': item['text']},
            ]}
        out = answer_report(self.report, '收入与利润增长能否持续', Model(response), research=research)
        self.assertEqual(len(out['findings']), 4)
        self.assertEqual(out['findings'][2]['source']['kind'], 'check')
        self.assertEqual(out['findings'][3]['source']['url'], announcement['url'])
        self.assertEqual(out['findings'][3]['source']['page'], 2)
        self.assertNotIn('私有方法摘要', str(out))
        self.assertNotIn('excerpt', str(out['research']))

    def test_no_report_evidence_skips_research_and_model(self):
        research, model = Mock(), Mock()
        out = answer_report(self.report, '🧪🪁', model, research=research)
        self.assertEqual(out['status'], 'no_evidence')
        research.assert_not_called()
        model.chat.assert_not_called()

    def test_risky_view_keeps_only_current_amounts_and_no_cross_period_checks(self):
        view = self.report['interim_view']
        view.update(risky=True, rows=[{'label': '营业收入', 'unit': '元', 'current': 20, 'yoy': 50}],
                    diagnosis=[{'title': '增长', 'detail': '同比增长', 'sources': [{'page': 2}]}])
        model = Model(lambda pack: {'findings': []})
        answer_report(self.report, '收入增长', model, research=lambda report, text: question_research(report, text, Mock(), local=False))
        self.assertEqual(model.request['checks'], [])
        self.assertNotIn('yoy', model.request['facts'][0])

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
        model.model = 'test-agentarts-model'
        model.question_id = None
        runtime = Mock(configured=True, connected=False, cache_id='test-runtime')
        runtime.for_question.return_value = model
        with tempfile.TemporaryDirectory() as tmp, patch('app.main.AgentArts.from_env', return_value=runtime):
            root = Path(tmp)
            with TestClient(create_app(root / 'reports.db', catalog_path=root / 'catalog.db')) as client:
                rid = client.post('/api/reports/upload', files={'file': ('report.txt', '本期营业成本上升，原材料价格有所波动。'.encode())}).json()['id']
                url = f'/api/reports/{rid}/question'
                self.assertEqual(client.post(url, json={'text': TEXT, 'consent': False}).status_code, 422)
                self.assertEqual(client.post(url, json={'text': TEXT, 'consent': True, 'research': 'true'}).status_code, 422)
                self.assertFalse(hasattr(model, 'request'))
                result = client.post(url, json={'text': '营业成本为什么变了呢', 'consent': True}).json()
                self.assertEqual(result['findings'][0]['source']['report_id'], rid)
                self.assertEqual(model.request['question'], '营业成本为什么变了呢')
                self.assertNotIn('methods', model.request)
                with patch('app.question_research.reading_methods', return_value=[]), patch('app.question_research.recent_disclosures', return_value={'status':'unavailable','sources':[]}) as lookup:
                    deep = client.post(url, json={'text': '营业成本为什么变了呢', 'consent': True, 'research': True}).json()
                    self.assertEqual(deep['provider'], 'agentarts')
                    self.assertEqual(deep['research']['public']['status'], 'unavailable')
                    lookup.assert_called_once()
                with patch.object(model, 'chat', side_effect=TimeoutError('raw provider message')):
                    response = client.post(url, json={'text': TEXT, 'consent': True}).json()
                self.assertEqual(response['status'], 'model_failed')
                self.assertEqual(response['provider'], 'agentarts')
                self.assertTrue(response['model_invoked'])
                self.assertIn('failure_reason', response)

    def test_background_question_returns_immediately_and_reuses_active_job(self):
        from app.main import create_app
        started = threading.Event()
        release = threading.Event()
        requests = []

        class SlowModel:
            model = 'test-agentarts-model'
            question_id = None

            def chat(self, system, user, **kwargs):
                requests.append(user)
                started.set()
                release.wait(2)
                return '{"findings":[]}'

        runtime = Mock(configured=True, connected=False, cache_id='test-runtime')
        runtime.for_question.return_value = SlowModel()
        try:
            with tempfile.TemporaryDirectory() as tmp, patch('app.main.AgentArts.from_env', return_value=runtime):
                root = Path(tmp)
                with TestClient(create_app(root / 'reports.db', catalog_path=root / 'catalog.db')) as client:
                    rid = client.post('/api/reports/upload', files={'file': ('report.txt', '本期营业成本上升，原材料价格有所波动。公司经营情况稳定。'.encode())}).json()['id']
                    url = f'/api/reports/{rid}/question'
                    headers = {'X-Huoyan-Background': 'true'}
                    body = {'text': '营业成本为什么变了呢', 'consent': True}
                    first = client.post(url, headers=headers, json=body).json()
                    self.assertIn(first['status'], ('queued', 'running'))
                    self.assertTrue(started.wait(1))
                    repeated = client.post(url, headers=headers, json=body).json()
                    self.assertEqual(repeated['id'], first['id'])
                    self.assertEqual(len(requests), 1)
                    conflict = client.post(url, headers=headers, json={'text': '其他观点', 'consent': True})
                    self.assertEqual(conflict.status_code, 409)
                    self.assertEqual(client.get(f'{url}/jobs/{first["id"]}').json()['status'], 'running')
                    release.set()
                    completed = self.wait_for_question(client, rid, first['id'])
                    self.assertEqual(completed['status'], 'done')
                    self.assertEqual(client.get(url).json()['id'], first['id'])
        finally:
            release.set()

    def wait_for_question(self, client, rid, jid):
        import time
        for _ in range(400):
            job = client.get(f'/api/reports/{rid}/question/jobs/{jid}').json()
            if job['status'] == 'done':
                return job
            time.sleep(0.005)
        self.fail('Background AgentArts question did not finish')
