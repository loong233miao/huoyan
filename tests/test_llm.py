import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from app.llm import LLM
from app.ask import ask
from test_narrative import report


class AdapterTest(unittest.TestCase):
    def reply(self, data):
        return mock.patch('urllib.request.urlopen', return_value=io.BytesIO(json.dumps(data).encode()))

    def test_responses_request_and_message_text(self):
        llm = LLM('https://example.invalid/v1/', 'test-key', 'gpt-6.1-sol', api_type='responses')
        data = {'status': 'completed', 'output': [
            {'type': 'reasoning', 'summary': [{'type': 'summary_text', 'text': 'private reasoning'}]},
            {'type': 'message', 'role': 'assistant', 'content': [
                {'type': 'output_text', 'text': 'first'}, {'type': 'output_text', 'text': 'second'}]}]}
        with self.reply(data) as opened:
            self.assertEqual(llm.chat('system instruction', 'user question', max_tokens=80), 'first\nsecond')
        request = opened.call_args.args[0]
        body = json.loads(request.data)
        self.assertEqual(request.full_url, 'https://example.invalid/v1/responses')
        self.assertEqual(request.get_header('Authorization'), 'Bearer test-key')
        self.assertEqual(body['instructions'], 'system instruction')
        self.assertEqual(body['input'], 'user question')
        self.assertEqual(body['model'], 'gpt-6.1-sol')
        self.assertFalse(body['store'])
        self.assertGreaterEqual(body['max_output_tokens'], 4096)
        self.assertNotIn('temperature', body)
        self.assertNotIn('messages', body)

    def test_chat_completions_stays_default(self):
        llm = LLM('https://example.invalid/v1', 'k', 'm')
        with self.reply({'choices': [{'message': {'content': 'answer'}}]}) as opened:
            self.assertEqual(llm.chat('system', 'question', 300), 'answer')
        request = opened.call_args.args[0]
        self.assertTrue(request.full_url.endswith('/chat/completions'))
        body = json.loads(request.data)
        self.assertEqual(body['max_tokens'], 300)
        self.assertEqual(body['messages'][1]['content'], 'question')

    def test_chat_empty_body_does_not_count_as_an_answer(self):
        llm = LLM('https://example.invalid/v1', 'k', 'm')
        for data in [{'choices': []}, {'choices': [{'message': {'content': None}}]}]:
            with self.reply(data), self.assertRaises(ValueError):
                llm.chat('s', 'u')

    def test_responses_rejects_failed_incomplete_empty_and_refused_results(self):
        llm = LLM('https://example.invalid/v1', 'k', 'm', api_type='responses')
        text = [{'type': 'message', 'role': 'assistant', 'content': [{'type': 'output_text', 'text': 'partial'}]}]
        for data in [
            {'status': 'incomplete', 'output': text},
            {'status': 'failed', 'error': {'message': 'sensitive upstream error'}, 'output': text},
            {'status': 'completed', 'output': []},
            {'status': 'completed', 'output': [{'type': 'reasoning', 'content': text}]},
            {'status': 'completed', 'output': [{'type': 'message', 'role': 'assistant', 'content': [{'type': 'refusal', 'refusal': 'no'}]}]},
        ]:
            with self.subTest(data=data), self.reply(data):
                with self.assertRaises(ValueError) as caught:
                    llm.chat('s', 'u')
                self.assertNotIn('sensitive upstream error', str(caught.exception))

    def test_responses_failure_is_explicit_without_rule_answer(self):
        llm = LLM('https://example.invalid/v1', 'k', 'm', api_type='responses')
        with self.reply({'status': 'incomplete', 'output': []}):
            result = ask(report(), '钱怎么没到账', llm=llm)
        self.assertEqual(result['mode'], 'unavailable')
        self.assertTrue(result['model_failed'])
        self.assertEqual(result['blocks'], [])
        self.assertIn('调用模型功能暂时失效', result['mode_note'])

    def test_responses_intent_and_summary_end_to_end(self):
        llm = LLM('https://example.invalid/v1', 'k', 'm', api_type='responses')
        def response(text):
            return io.BytesIO(json.dumps({'status': 'completed', 'output': [
                {'type': 'message', 'role': 'assistant', 'content': [{'type': 'output_text', 'text': text}]}]}).encode())
        with mock.patch('urllib.request.urlopen', side_effect=[
            response('{"intents":["cash"]}'), response('每元利润只带来 0.23 元现金。明年增长 300%。')]):
            result = ask(report(), '钱呢', llm=llm)
        self.assertEqual(result['mode'], 'model')
        self.assertIn('0.23', result['summary'])
        self.assertNotIn('300', result['summary'])

    def test_invalid_api_type_is_not_silently_changed(self):
        with self.assertRaises(ValueError):
            LLM('https://example.invalid/v1', 'k', 'm', api_type='typo')


class ConfigTest(unittest.TestCase):
    def test_private_settings_and_env_override(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict('os.environ', {}, clear=True):
            path = Path(tmp) / 'model.json'
            path.write_text(json.dumps({'base_url': 'https://example.invalid/v1', 'api_key': 'local-test-key',
                                        'model': 'gpt-6.1-sol', 'api_type': 'responses'}))
            llm = LLM.from_env(config_path=path)
            self.assertTrue(llm.enabled)
            self.assertEqual(llm.api_type, 'responses')
            with mock.patch.dict('os.environ', {'HUOYAN_LLM_MODEL': 'override', 'HUOYAN_LLM_API_KEY': ''}):
                llm = LLM.from_env(config_path=path)
                self.assertEqual(llm.model, 'override')
                self.assertFalse(llm.enabled, 'explicit empty key disables private settings')

    def test_missing_private_file_is_disabled(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict('os.environ', {}, clear=True):
            self.assertFalse(LLM.from_env(config_path=Path(tmp) / 'absent.json').enabled)

    def test_environment_only_configuration_preserves_original_route(self):
        env = {'HUOYAN_LLM_BASE_URL': 'https://example.invalid/v1',
               'HUOYAN_LLM_MODEL': 'm', 'HUOYAN_LLM_API_KEY': 'test-key'}
        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict('os.environ', env, clear=True):
            llm = LLM.from_env(config_path=Path(tmp) / 'absent.json')
            self.assertTrue(llm.enabled)
            self.assertEqual(llm.api_type, 'chat_completions')
            with mock.patch.dict('os.environ', {'HUOYAN_LLM_API_TYPE': 'responses'}):
                self.assertEqual(LLM.from_env(config_path=Path(tmp) / 'absent.json').api_type, 'responses')

    def test_bad_config_reports_no_secrets(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict('os.environ', {}, clear=True):
            path = Path(tmp) / 'model.json'
            for content in ['{"api_key":"secret-value",', '["secret-value"]', '{"api_key":123}']:
                path.write_text(content)
                with self.subTest(content=content), self.assertRaises(ValueError) as caught:
                    LLM.from_env(config_path=path)
                self.assertNotIn('secret-value', str(caught.exception))


if __name__ == '__main__':
    unittest.main()
