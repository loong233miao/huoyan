import importlib.util
import asyncio
import os
import sys
import unittest
from pathlib import Path
from types import ModuleType
from unittest.mock import AsyncMock, Mock, patch

import httpx


class RuntimeCredentialTest(unittest.TestCase):
    def setUp(self):
        self.context = Mock()
        self.identity = Mock()

        class SdkException(Exception):
            pass

        entrypoint = Mock()
        entrypoint.entrypoint.side_effect = lambda fn: fn
        modules = {
            'agentarts.sdk': {'AgentArtsRuntimeApp': lambda: entrypoint},
            'agentarts.sdk.runtime.context': {'AgentArtsRuntimeContext': self.context},
            'agentarts.sdk.service.identity.identity_client': {'IdentityClient': self.identity},
            'agentarts.sdk.utils.constant': {'get_region': lambda: 'cn-southwest-2'},
            'huaweicloudsdkcore.exceptions.exceptions': {'SdkException': SdkException},
        }
        mocks = {name: ModuleType(name) for name in modules}
        for name, attributes in modules.items():
            vars(mocks[name]).update(attributes)
        mock_imports = patch.dict(sys.modules, mocks)
        mock_imports.start()
        self.addCleanup(mock_imports.stop)
        spec = importlib.util.spec_from_file_location(
            'huoyan_cloud_runtime', Path(__file__).resolve().parents[1] / 'agentarts_runtime' / 'app.py')
        self.runtime = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.runtime)
        self.sdk_error = SdkException

    def test_reads_encrypted_credential_using_request_workload_identity(self):
        self.context.get_workload_access_token.return_value = 'scoped-token'
        fetch = self.identity.return_value.get_resource_api_key
        fetch.return_value = 'model-test-key'
        with patch.dict(os.environ, {'HUOYAN_RUNTIME_MODEL_CREDENTIAL_PROVIDER': 'huoyan-model'}, clear=True):
            self.assertEqual(self.runtime.model_api_key(), 'model-test-key')
        self.identity.assert_called_once_with(region='cn-southwest-2')
        fetch.assert_called_once_with(provider_name='huoyan-model', workload_access_token='scoped-token')

    def test_no_ambient_fallback_when_runtime_identity_is_missing(self):
        self.context.get_workload_access_token.return_value = None
        config = {'HUOYAN_RUNTIME_MODEL_CREDENTIAL_PROVIDER': 'huoyan-model',
                  'HUOYAN_RUNTIME_MODEL_API_KEY': 'do-not-fall-back'}
        with patch.dict(os.environ, config, clear=True), self.assertRaisesRegex(ValueError, 'workload identity'):
            self.runtime.model_api_key()
        self.identity.assert_not_called()

    def test_cloud_credential_error_does_not_expose_upstream_details(self):
        self.context.get_workload_access_token.return_value = 'scoped-token'
        self.identity.return_value.get_resource_api_key.side_effect = self.sdk_error('sensitive-detail')
        with patch.dict(os.environ, {'HUOYAN_RUNTIME_MODEL_CREDENTIAL_PROVIDER': 'huoyan-model'}, clear=True):
            with self.assertRaisesRegex(ValueError, '^Model credential unavailable$'):
                self.runtime.model_api_key()

    def test_locally_injected_key_works_without_a_provider(self):
        with patch.dict(os.environ, {'HUOYAN_RUNTIME_MODEL_API_KEY': 'local-test-key'}, clear=True):
            self.assertEqual(self.runtime.model_api_key(), 'local-test-key')
        self.identity.assert_not_called()

    def test_question_capability_probe_is_model_free(self):
        payload = {'protocol': 'huoyan-filing-v1', 'report_kind': 'annual'}
        with patch.object(self.runtime, 'read_filing', new_callable=AsyncMock) as model:
            self.assertEqual(asyncio.run(self.runtime.handler(payload | {'phase': 'question_check'})),
                             {'action': 'answer_question'})
            self.assertEqual(asyncio.run(self.runtime.handler(payload | {'phase': 'plan'})),
                             {'action': 'verify_filing'})
            model.assert_not_called()

    def test_question_runs_a_separate_grounded_workflow(self):
        facts = {'question': '现金是否跟上利润？', 'sources': []}
        payload = {'protocol': 'huoyan-filing-v1', 'report_kind': 'interim', 'phase': 'question',
                   'facts': facts, 'instructions': 'ground your response', 'max_tokens': 5000}
        result = {'analysis': {'findings': []}, 'model': 'model-name'}
        with patch.object(self.runtime, 'read_filing', new_callable=AsyncMock, return_value=result) as model:
            self.assertEqual(asyncio.run(self.runtime.handler(payload)), result)
            self.assertEqual(model.await_args.kwargs, {'question': True})
            self.assertEqual(model.await_args.args[2], facts)
            self.assertIsNone(model.await_args.args[3])
            response = asyncio.run(self.runtime.handler(payload | {'facts': {'sources': []}}))
            self.assertEqual(response.status_code, 422)
            model.assert_awaited_once()

    def test_missing_identity_is_logged_as_a_specific_failure(self):
        self.context.get_workload_access_token.return_value = None
        config = {'HUOYAN_RUNTIME_MODEL_CREDENTIAL_PROVIDER': 'huoyan-model',
                  'HUOYAN_RUNTIME_MODEL_BASE_URL': 'https://model.invalid/v1',
                  'HUOYAN_RUNTIME_MODEL_NAME': 'test-model', 'HUOYAN_RUNTIME_MODEL_API_TYPE': 'responses'}
        payload = {'protocol': 'huoyan-filing-v1', 'report_kind': 'annual', 'phase': 'question',
                   'facts': {'question': 'private question', 'sources': []}, 'instructions': 'test', 'max_tokens': 20}
        with patch.dict(os.environ, config, clear=True), self.assertLogs('huoyan.agentarts', level='WARNING') as logs:
            response = asyncio.run(self.runtime.handler(payload))
        self.assertEqual(response.status_code, 502)
        self.assertIn('missing_workload_identity', logs.output[0])
        self.assertNotIn('private question', logs.output[0])
        self.identity.assert_not_called()

    def test_question_log_matches_web_receipt_without_logging_the_question(self):
        payload = {'protocol': 'huoyan-filing-v1', 'report_kind': 'annual', 'phase': 'question',
                   'question_id': 'ab12cd34ef567890', 'instructions': 'test', 'max_tokens': 20,
                   'facts': {'question': 'private question', 'sources': []}}
        result = {'analysis': {'findings': []}, 'model': 'test-model'}
        with patch.object(self.runtime, 'read_filing', new_callable=AsyncMock, return_value=result) as model, \
                self.assertLogs('huoyan.agentarts', level='INFO') as logs:
            response = asyncio.run(self.runtime.handler(payload))
            self.assertEqual(response['question_id'], payload['question_id'])
            self.assertIn(payload['question_id'], logs.output[-1])
            self.assertNotIn('private question', str(logs.output))
            invalid = asyncio.run(self.runtime.handler(payload | {'question_id': 'invalid\nextra'}))
            self.assertEqual(invalid.status_code, 422)
            model.assert_awaited_once()

    def test_responses_questions_keep_json_instruction_without_provider_format_override(self):
        config = {'HUOYAN_RUNTIME_MODEL_API_KEY': 'test-key',
                  'HUOYAN_RUNTIME_MODEL_BASE_URL': 'https://model.invalid/v1',
                  'HUOYAN_RUNTIME_MODEL_NAME': 'test-model', 'HUOYAN_RUNTIME_MODEL_API_TYPE': 'responses'}
        client = AsyncMock(spec=httpx.AsyncClient)
        client.__aenter__.return_value = client
        request = httpx.Request('POST', 'https://model.invalid/v1/responses')
        client.post.return_value = httpx.Response(200, request=request, json={
            'status': 'completed', 'output': [{'type': 'message', 'role': 'assistant', 'content': [
                {'type': 'output_text', 'text': '{"findings": [], "topics": []}'}]}]})
        with patch.dict(os.environ, config, clear=True), patch.object(self.runtime.httpx, 'AsyncClient', return_value=client):
            result = asyncio.run(self.runtime.read_filing('annual', 'Return JSON.', {}, None, 5000, question=True))
            question_request = client.post.await_args.kwargs['json']
            asyncio.run(self.runtime.read_filing('annual', 'Return JSON.', {}, {}, 5000))
            analysis_request = client.post.await_args.kwargs['json']
        self.assertEqual(result['analysis']['findings'], [])
        self.assertIn('Return JSON.', question_request['instructions'])
        self.assertNotIn('text', question_request)
        self.assertNotIn('text', analysis_request)
