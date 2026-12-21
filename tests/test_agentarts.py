import json
import time
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch

import httpx
from fastapi.testclient import TestClient

from app.agentarts import AgentArts
from app.catalog import Catalog
from app.llm import LLM
from app.main import Store, create_app
from test_catalog import annual
from test_filing_verification import parsed
from test_narrative import report as annual_fixture
from test_periodic import Q1, H1


class AgentArtsTest(unittest.TestCase):
    def test_iam_signs_both_calls_with_the_same_session(self):
        signed_requests = []
        sent = []
        url = 'https://test.cn-southwest-2.huaweicloud-agentarts.com/runtimes/huoyan/invocations?endpoint=Latest'

        class Signer:
            def __init__(self, *, algorithm, region_id):
                self.settings = (algorithm, region_id)

            def Sign(self, request):
                signed_requests.append((self.settings, request, self.Key, self.Secret))
                request.headers['Authorization'] = 'V11-HMAC-SHA256 test-signature'

        def request_factory(method, url, headers, body):
            return SimpleNamespace(method=method, url=url, headers=headers.copy(), body=body)

        def transport(request):
            sent.append(request)
            payload = json.loads(request.content)
            result = ({'action': 'verify_filing'} if payload['phase'] == 'plan'
                      else {'analysis': {'topics': []}, 'model': 'cloud-model'})
            return httpx.Response(200, json=result)

        sdk = SimpleNamespace(signer=SimpleNamespace(Signer=Signer, HttpRequest=request_factory))
        with patch.dict('os.environ', {'HUOYAN_AGENTARTS_AUTH': 'iam', 'HUOYAN_AGENTARTS_URL': url,
                                       'HUOYAN_AGENTARTS_REGION': 'cn-southwest-2',
                                       'HUAWEICLOUD_SDK_AK': 'test-ak', 'HUAWEICLOUD_SDK_SK': 'test-sk',
                                       'HUAWEICLOUD_SDK_SECURITY_TOKEN': 'test-sts'}, clear=True), \
                patch.dict('sys.modules', {'apig_sdk': sdk}):
            remote = AgentArts.from_env()
            remote._transport = httpx.MockTransport(transport)
            reading, _ = remote.bound('annual', lambda: {'status': 'checked', 'facts': []})
            self.assertEqual(json.loads(reading.chat('instructions', '{}')), {'topics': []})

        self.assertEqual(len(signed_requests), 2)
        self.assertEqual(sent[0].headers['X-Hw-Agentarts-Session-Id'], sent[1].headers['X-Hw-Agentarts-Session-Id'])
        for (settings, signing, ak, sk), request in zip(signed_requests, sent):
            self.assertEqual(settings, ('V11-HMAC-SHA256', 'cn-southwest-2'))
            self.assertEqual((ak, sk), ('test-ak', 'test-sk'))
            self.assertEqual(signing.url, url.partition('?')[0])
            self.assertEqual(str(request.url), url)
            self.assertEqual(signing.body.encode(), request.content)
            self.assertEqual(request.headers['Authorization'], 'V11-HMAC-SHA256 test-signature')
            self.assertEqual(request.headers['X-Security-Token'], 'test-sts')
            self.assertNotIn(b'test-sk', request.content)

    def test_iam_does_not_send_credentials_to_another_domain(self):
        with patch.dict('os.environ', {'HUOYAN_AGENTARTS_AUTH': 'iam',
                                       'HUOYAN_AGENTARTS_URL': 'https://test.invalid/invocations',
                                       'HUAWEICLOUD_SDK_AK': 'test-ak', 'HUAWEICLOUD_SDK_SK': 'test-sk'}, clear=True):
            remote = AgentArts.from_env()
            with self.assertRaisesRegex(ValueError, 'Invalid AgentArts IAM endpoint'):
                remote.bound('annual', lambda: self.fail('Unexpected verification'))

    def run_route(self, kind, reject=False, fail_model=False):
        calls = []
        model = LLM('https://direct.invalid/v1', 'private-direct-key', 'direct-model')
        next_report = parsed('半年度报告', H1)
        if kind == 'annual':
            current = annual_fixture()
            current['diagnosis']['facts'][0].update(period='2024年度', previous_period='2023年度')
            disclosure = annual(15, '2025年年度报告', '2026-04-22', '300502', '新易盛')
            next_report = {'profile': {'code': {'value': '300502'}, 'year': {'value': '2025'}}, 'diagnosis': {'facts': [
                {'id': 'revenue', 'unit': '元', 'period': '2025年度', 'previous_period': '2024年度',
                 'current': '200', 'previous': '279', 'page': 7}]}}
            analysis = {'topics': [{'id': 'growth', 'verdict': '利润增速高于收入。'}]}
        else:
            current = parsed('第一季度报告', Q1)
            disclosure = annual(12, '2026年半年度报告', '2026-08-30', '002685', '华东重机')
            analysis = {'findings': []}

        def runtime(request):
            self.assertEqual(request.headers['Authorization'], 'Bearer runtime-key')
            body = json.loads(request.content)
            calls.append(body)
            self.assertEqual(body['report_kind'], kind)
            self.assertNotIn('private-direct-key', request.content.decode())
            if body['phase'] == 'plan':
                self.assertEqual(set(body), {'phase', 'protocol', 'report_kind'})
                action = {'action': 'verify_filing'} if not reject else {'action': 'verify_filing', 'url': 'https://other.invalid'}
                return httpx.Response(200, json=action)
            self.assertEqual(body['verification']['status'], 'checked')
            self.assertTrue(body['facts'])
            if fail_model:
                return httpx.Response(503, text='private error')
            return httpx.Response(200, json={'analysis': analysis, 'model': 'cloud-model'})

        remote = AgentArts('https://runtime.invalid/v1/runtimes/huoyan/invocations', 'runtime-key',
                           transport=httpx.MockTransport(runtime))
        with TemporaryDirectory() as tmp, patch('app.main.LLM.from_env', return_value=model), \
                patch('app.main.AgentArts.from_env', return_value=remote), patch.object(model, 'chat') as direct:
            db, index = Path(tmp) / 'reports.db', Path(tmp) / 'catalog.db'
            Catalog(index).save('test', [disclosure], {}, kind='annual' if kind == 'annual' else 'h1')
            Store(db).save(current)
            with TestClient(create_app(db, catalog_path=index)) as client, \
                    patch.object(Store, 'upgrade', autospec=True, side_effect=lambda _, r: r), \
                    patch('app.main.download_annual', return_value=b'document') as download, \
                    patch('app.main.parse_upload', return_value=next_report):
                endpoint = 'analysis' if kind == 'annual' else 'interim-analysis'
                url = f"/api/reports/{current['id']}/{endpoint}"
                self.assertTrue(client.get('/api/status').json()['agentarts_configured'])
                self.assertFalse(client.get('/api/status').json()['agentarts_connected'])
                self.assertIn('调用华为云 AgentArts', client.get('/api/status').json()['claim_check'])
                self.assertEqual(client.get(url).json()['job']['status'], 'idle')
                self.assertEqual(client.post(url, json={'consent': False}).status_code, 422)
                self.assertEqual(calls, [])
                self.assertEqual(client.post(url, json={'consent': True}).status_code, 200)
                for _ in range(150):
                    result = client.get(url).json()
                    if result['job']['status'] != 'running':
                        break
                    time.sleep(.01)
                if reject or fail_model:
                    self.assertEqual(result['job']['status'], 'failed')
                    self.assertNotIn('private error', json.dumps(result))
                    self.assertFalse(client.get('/api/status').json()['agentarts_connected'])
                    self.assertEqual(download.call_count, 0 if reject else 1)
                    if fail_model:
                        self.assertEqual(result['job']['filing_verification']['status'], 'checked')
                else:
                    self.assertEqual(result['job']['status'], 'done')
                    saved = result['analysis' if kind == 'annual' else 'result']
                    self.assertEqual(saved['provider'], 'agentarts')
                    self.assertEqual(saved['model'], 'cloud-model')
                    self.assertEqual(saved['filing_verification']['facts'][0]['change'], '-28.32' if kind == 'annual' else '-9.09')
                    self.assertTrue(client.get('/api/status').json()['agentarts_connected'])
                    self.assertEqual(client.post(url, json={'consent': True}).status_code, 200)
                    self.assertEqual(download.call_count, 1)
                self.assertEqual([body['phase'] for body in calls], ['plan'] if reject else ['plan', 'analyze'])
                direct.assert_not_called()

    def test_annual_and_interim_use_runtime(self):
        for kind in ('annual', 'interim'):
            with self.subTest(kind=kind):
                self.run_route(kind)

    def test_rejects_unapproved_action(self):
        self.run_route('interim', reject=True)

    def test_model_outage_keeps_local_filing_verification(self):
        self.run_route('interim', fail_model=True)
