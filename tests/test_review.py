import json
import unittest
from unittest import mock

from app.review import local_review, ReviewService, ReviewLimit
from app.llm import LLM
from test_narrative import report


class ReviewTest(unittest.TestCase):
    def test_margin_uses_percentage_point_change_not_money_growth(self):
        r = report()
        r['diagnosis']['indicators'] = [{'id': 'gross_margin', 'label': '毛利率', 'previous': '30', 'current': '25', 'change_pp': '-5'}]
        margin = local_review(r)['topics'][0]
        self.assertTrue(any('30%' in x['text'] and '25%' in x['text'] and '-5' in x['text'] and '个百分点' in x['text'] for x in margin['calculations']))

    def test_concurrent_review_is_rejected_without_second_request(self):
        service = ReviewService()
        llm = LLM('https://example.invalid/v1', 'k', 'm')
        def nested(*args, **kwargs):
            with self.assertRaises(ReviewLimit):
                service.run(report(), llm)
            return '{"selections":[]}'
        with mock.patch.object(llm, 'chat', side_effect=nested) as chat:
            service.run(report(), llm)
        self.assertEqual(chat.call_count, 1)

    def test_local_review_finds_sources_and_calculations_without_model(self):
        r = report()
        result = local_review(r)
        self.assertEqual(result['mode'], 'local')
        research = next(t for t in result['topics'] if t['id'] == 'research')
        self.assertTrue(any(c['sources'] for c in research['checks']))
        self.assertTrue(research['calculations'])
        self.assertTrue(any(s['page'] == 19 for c in research['checks'] for s in c['sources']))
        self.assertIn('不等于', result['notice'])

    def test_missing_text_is_not_declared_undisclosed(self):
        result = local_review(report(pages=[(1, '无关文字')]))
        checks = [c for t in result['topics'] for c in t['checks']]
        self.assertTrue(all(c['status'] == 'not_found' for c in checks))
        self.assertTrue(all('未找到' in c['result'] for c in checks))

    def test_model_only_uses_validated_exact_quotes_and_server_pages(self):
        r = report()
        local = local_review(r)
        check = next(c for t in local['topics'] for c in t['checks'] if c['sources'])
        src = check['sources'][0]
        reply = {'selections': [
            {'check_id': check['id'], 'source_id': src['id'], 'quote': src['quote'], 'page': 999},
            {'check_id': check['id'], 'source_id': src['id'], 'quote': '凭空编造的证据，增长9999%'},
            {'check_id': 'unknown', 'source_id': src['id'], 'quote': src['quote']}]}
        llm = LLM('https://example.invalid/v1', 'k', 'm')
        with mock.patch.object(llm, 'chat', return_value=json.dumps(reply)) as chat:
            result = ReviewService().run(r, llm)
        self.assertEqual(chat.call_count, 1)
        self.assertLess(len(chat.call_args.args[1]), 15000)
        self.assertEqual(result['mode'], 'model')
        model_sources = [s for t in result['topics'] for c in t['checks'] for s in c.get('selected', [])]
        self.assertEqual(len(model_sources), 1)
        self.assertEqual(model_sources[0]['page'], src['page'])
        self.assertNotIn('9999', str(result))
        self.assertIn('不等于', result['notice'])

    def test_cached_review_and_modified_report_invalidation(self):
        service = ReviewService()
        llm = LLM('https://example.invalid/v1', 'k', 'm')
        r = report()
        with mock.patch.object(llm, 'chat', return_value='{"selections":[]}') as chat:
            service.run(r, llm)
            second = service.run(r, llm)
            self.assertTrue(second['cached'])
            r['evidence'][0]['text'] += ' changed'
            service.run(r, llm)
        self.assertEqual(chat.call_count, 2)

    def test_errors_are_safe_and_rate_limited(self):
        service = ReviewService(limit=1)
        llm = LLM('https://example.invalid/v1', 'k', 'm')
        with mock.patch.object(llm, 'chat', side_effect=OSError('secret-token upstream response')) as chat:
            result = service.run(report(), llm)
            self.assertEqual(result['mode'], 'local')
            self.assertTrue(result['model_failed'])
            self.assertIn('调用模型功能暂时失效', result['model_note'])
            self.assertNotIn('secret-token', str(result))
            with self.assertRaises(ReviewLimit):
                service.run(report(), llm)
        self.assertEqual(chat.call_count, 1)

    def test_disabled_model_never_calls(self):
        llm = LLM()
        with mock.patch.object(llm, 'chat') as chat:
            result = ReviewService().run(report(), llm)
        self.assertEqual(result['mode'], 'local')
        chat.assert_not_called()

    def test_missing_candidates_do_not_consume_model_quota(self):
        service = ReviewService(limit=1)
        llm = LLM('https://example.invalid/v1', 'k', 'm')
        with mock.patch.object(llm, 'chat', return_value='{"selections":[]}') as chat:
            service.run(report(pages=[(1, '无关文字')]), llm)
            service.run(report(), llm)
        self.assertEqual(chat.call_count, 1)
