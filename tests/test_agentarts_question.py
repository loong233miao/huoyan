import json
import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import httpx
from fastapi.testclient import TestClient

from app.agentarts import AgentArts
from app.llm import LLM
from app.main import Store, create_app
from test_filing_verification import parsed
from test_narrative import report as annual_fixture
from test_periodic import H1, Q3


class AgentArtsQuestionTest(unittest.TestCase):
    def test_receipt_must_match_when_present_and_legacy_runtime_has_no_receipt(self):
        runtime = AgentArts()
        response = {'model': 'sample', 'analysis': {'findings': []}}
        with patch.object(runtime, '_invoke', return_value=response) as invoke:
            legacy = runtime.for_question('interim')
            legacy.chat('test', '{}')
            self.assertIsNone(legacy.question_id)
            invoke.return_value = response | {'question_id': 'unrelated'}
            with self.assertRaisesRegex(ValueError, 'Mismatched'):
                runtime.for_question('interim').chat('test', '{}')

    def exercise(self, kind, *, fail=False, enabled=True, overview=False, default_route=False):
        question = '赚得不少，钱怎么没到账？' if overview else '营业收入情况怎么样？'
        quote = '公司销售商品收到的现金增加，回款情况改善。' if overview else '本期营业收入增长，主要产品销售增加。'
        filing = {'annual': annual_fixture, 'q3': lambda: parsed('第三季度报告', Q3),
                  'h1': lambda: parsed('半年度报告', H1)}[kind]()
        if kind == 'annual':
            filing['diagnosis']['indicators'][0].update(label='毛利率', unit='%', fact_ids=['revenue'])
        filing['evidence'].insert(0, {'id': 'q-evidence', 'page': 1, 'text': quote})
        requests = []

        def invoke(req):
            body = json.loads(req.content)
            requests.append(body)
            self.assertEqual(req.headers['authorization'], 'Bearer runtime-key')
            self.assertEqual(body['phase'], 'question')
            self.assertRegex(body['question_id'], r'^[a-f0-9]{16}$')
            self.assertNotIn('question_id', body['facts'])
            self.assertEqual(body['report_kind'], 'annual' if kind == 'annual' else 'interim')
            self.assertEqual(body['facts']['question'], question)
            self.assertNotIn('direct-key', req.content.decode())
            self.assertNotIn('verification', body)
            if fail:
                return httpx.Response(502, text='sensitive upstream failure')
            source = next(s for s in body['facts']['sources'] if quote in s['text'])
            return httpx.Response(200, json={'analysis': {'findings': [
                {'answer': '本期收入增长了123456789.12%。', 'quote': quote, 'source_id': source['id']},
                {'answer': '报告披露销售回款改善。' if overview else '原文说明本期营业收入增长。',
                 'quote': quote, 'source_id': source['id']},
            ]}, 'model': 'gpt-6.2-sol', 'question_id': body['question_id']})

        remote = AgentArts('https://runtime.invalid/runtimes/huoyan/invocations', 'runtime-key',
                           transport=httpx.MockTransport(invoke))
        direct = LLM('https://model.invalid/v1', 'direct-key', 'direct')
        with TemporaryDirectory() as tmp, patch('app.main.AgentArts.from_env', return_value=remote), \
                patch('app.main.LLM.from_env', return_value=direct), \
                patch.dict('os.environ', {'HUOYAN_AGENTARTS_QUESTIONS': '1' if enabled else '0'}), \
                patch.object(Store, 'upgrade', autospec=True, side_effect=lambda _, r: r), \
                patch.object(direct, 'chat', return_value='{"findings":[]}') as direct_chat:
            db = Path(tmp) / 'reports.db'
            if default_route:
                os.environ.pop('HUOYAN_AGENTARTS_QUESTIONS', None)
            Store(db).save(filing)
            with TestClient(create_app(db, catalog_path=Path(tmp) / 'catalog.db')) as client:
                base = f"/api/reports/{filing['id']}"
                report = client.get(base).json()
                self.assertTrue(report['question_model_configured'])
                self.assertEqual(report['question_model_provider'], 'agentarts' if enabled else 'direct')
                wrong_provider = 'direct' if enabled else 'agentarts'
                blocked = client.post(base + '/question', json={'text': question, 'consent': True, 'provider': wrong_provider})
                self.assertEqual(blocked.status_code, 409)
                direct_chat.assert_not_called()
                self.assertEqual(client.post(base + '/passages', json={'text': question}).status_code, 200)
                route = base + ('/ask' if overview else '/question')
                if overview:
                    self.assertEqual(client.get('/api/status').json()['ask'], 'agentarts')
                    self.assertEqual(client.post(route, json={'text': question}).status_code, 422)
                self.assertEqual(client.post(route, json={'text': question, 'consent': False}).status_code, 422)
                self.assertEqual(client.post(base + '/claim', json={'text': question, 'rules_only': True}).status_code, 200)
                self.assertEqual(requests, [])
                result = client.post(route, json={'text': question, 'consent': True}).json()
                if enabled:
                    direct_chat.assert_not_called()
                    self.assertEqual(len(requests), 1)
                    if fail:
                        self.assertEqual(result['status'], 'model_failed')
                        self.assertEqual(result['provider'], 'agentarts')
                        self.assertTrue(result['model_invoked'])
                        self.assertIn('暂不可用', result['failure_reason'])
                    else:
                        self.assertEqual(result['provider'], 'agentarts')
                        self.assertEqual(result['question_id'], requests[0]['question_id'])
                        self.assertEqual(result['model'], 'gpt-6.2-sol')
                        self.assertEqual(result['status'], 'answered')
                        self.assertEqual(len(result['findings']), 1)
                        self.assertEqual(result['findings'][0]['source']['quote'], quote)
                        self.assertEqual(result['findings'][0]['source']['page'], 1)
                    no_evidence = client.post(route, json={'text': '🧪🪁', 'consent': True}).json()
                    self.assertEqual(no_evidence['status'], 'no_evidence')
                    self.assertEqual(no_evidence['provider'], 'agentarts')
                    self.assertFalse(no_evidence['model_invoked'])
                    self.assertEqual(len(requests), 1)
                else:
                    self.assertEqual(requests, [])
                    direct_chat.assert_called_once()

    def test_questions_use_agentarts_for_all_filing_periods(self):
        for kind in ('annual', 'h1', 'q3'):
            with self.subTest(kind=kind):
                self.exercise(kind)

    def test_runtime_error_is_not_retried_against_direct_model(self):
        self.exercise('q3', fail=True)

    def test_overview_ask_uses_single_agentarts_call_and_page_citation(self):
        self.exercise('annual', overview=True)

    def test_overview_ask_does_not_use_direct_model_on_runtime_error(self):
        self.exercise('annual', overview=True, fail=True)

    def test_legacy_runtime_can_leave_question_on_direct_model(self):
        self.exercise('annual', enabled=False)

    def test_configured_runtime_takes_priority_over_direct_by_default(self):
        self.exercise('q3', default_route=True)

    def test_incomplete_runtime_never_sends_questions_to_direct_model(self):
        direct = LLM('https://model.invalid/v1', 'direct-key', 'direct')
        with TemporaryDirectory() as tmp, patch.dict(os.environ, {'HUOYAN_AGENTARTS_URL': 'https://runtime.invalid/invocations'}, clear=True), \
                patch('app.main.LLM.from_env', return_value=direct), patch.object(direct, 'chat') as chat, \
                TestClient(create_app(Path(tmp) / 'reports.db', catalog_path=Path(tmp) / 'catalog.db')) as client:
            self.assertEqual(client.get('/api/status').json()['ask'], 'agentarts')
            report = client.post('/api/reports/upload', files={'file': ('example.txt', '本期营业收入增长。'.encode())}).json()
            self.assertFalse(report['question_model_configured'])
            result = client.post(f"/api/reports/{report['id']}/question", json={'text': '营业收入情况？', 'consent': True})
            self.assertEqual(result.json()['status'], 'not_configured')
            chat.assert_not_called()
