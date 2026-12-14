import unittest
import tempfile
from pathlib import Path
from unittest import mock

from app.ask import ask, understand
from app.llm import firewall, LLM
from test_narrative import report


class UnderstandTest(unittest.TestCase):
    def test_fuzzy_wording_maps_to_intents(self):
        cases = {
            '这家公司赚得不少，怎么感觉钱没到账？': 'cash',
            '客户是不是欠了很多钱': 'receivables',
            '东西是不是卖不出去了': 'inventory',
            '利润是不是靠补贴撑的': 'nonrecurring',
            '和去年比是不是变差了': 'trend',
            '管理层怎么解释的': 'explain',
            '这公司整体怎么样，有没有坑': 'overview',
        }
        for text, intent in cases.items():
            with self.subTest(text=text):
                self.assertEqual(understand(text)['intents'][0], intent)

    def test_market_question_is_redirected_not_answered(self):
        u = understand('现在能买吗，会不会跌')
        self.assertEqual(u['intents'][0], 'market')
        self.assertEqual(understand('适合投资吗')['intents'][0], 'market')
        self.assertEqual(understand('值不值得买')['intents'][0], 'market')

    def test_claim_with_inference_routes_to_claim_check(self):
        self.assertEqual(understand('收入增加但利润没怎么涨，说明快到顶了')['route'], 'claim')


class AskTest(unittest.TestCase):
    def test_answer_has_understanding_blocks_and_sources(self):
        a = ask(report(), '钱怎么没到账？')
        self.assertEqual(a['mode'], 'rules')
        self.assertIn('现金', a['understood'])
        lines = [l for b in a['blocks'] for l in b['lines']]
        self.assertTrue(any('0.23' in l['text'] for l in lines))
        self.assertTrue(all(l['tag'] in ('原文', '计算', '规则', '缺失', '研判') for l in lines))
        self.assertTrue(a['alternatives'], 'offers other readings of an unclear question')

    def test_explain_intent_uses_management_reasons(self):
        a = ask(report(), '应收为什么涨这么多')
        text = ' '.join(l['text'] for b in a['blocks'] for l in b['lines'])
        self.assertIn('账期内应收货款增加', text)
        self.assertIn('76.00', text)

    def test_market_answer_refuses_prediction(self):
        a = ask(report(), '能买吗')
        text = a['understood'] + ' '.join(l['text'] for b in a['blocks'] for l in b['lines'])
        self.assertIn('不预测', text)
        self.assertTrue(a['blocks'], 'still offers what can be checked')

    def test_explicit_investment_question_cannot_lose_boundary_to_model(self):
        llm = LLM('https://example.invalid/v1', 'k', 'm')
        with mock.patch.object(llm, 'chat', return_value='{"intents":["overview"]}') as chat:
            a = ask(report(), '适合投资吗', llm=llm)
        self.assertEqual(a['intents'][0], 'market')
        self.assertIn('不预测', a['understood'])
        chat.assert_not_called()

    def test_picked_reading_overrides_guess(self):
        a = ask(report(), '钱怎么没到账', intent='inventory')
        self.assertEqual(a['intents'], ['inventory'])

    def test_unknown_question_falls_back_to_fulltext(self):
        a = ask(report(), '股份支付')
        self.assertEqual(a['route'], 'search')
        self.assertTrue(a['hits'])
        self.assertEqual(a['hits'][0]['page'], 19)

    def test_claim_route_returns_claim_result(self):
        a = ask(report(), '收入增加，但是净利润没有明显增长，说明股价即将下跌')
        self.assertEqual(a['route'], 'claim')
        self.assertIn('atoms', a['claim'])


class FirewallTest(unittest.TestCase):
    def test_sentences_with_unknown_numbers_are_dropped(self):
        text, dropped = firewall('每元利润带来 0.23 元现金。预计明年增长 35%。应收增速快 76.00 个百分点。', ['0.23', '76.00'])
        self.assertIn('0.23', text)
        self.assertIn('76.00', text)
        self.assertNotIn('35%', text)
        self.assertEqual(dropped, 1)

    def test_number_formats_are_normalised(self):
        text, dropped = firewall('收入 248.42 亿元，同比 187.3%。', ['248.42', '187.30'])
        self.assertEqual(dropped, 0)


class LLMTest(unittest.TestCase):
    def test_disabled_without_env(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict('os.environ', {}, clear=True):
            self.assertFalse(LLM.from_env(config_path=Path(tmp) / 'absent.json').enabled)

    def test_model_intent_is_used_and_validated(self):
        llm = LLM('https://example.invalid/v1', 'k', 'm')
        with mock.patch.object(llm, 'chat', return_value='{"intents": ["inventory", "not-a-real-intent"]}'):
            a = ask(report(), '货是不是压在仓库里了', llm=llm)
        self.assertEqual(a['mode'], 'model')
        self.assertEqual(a['intents'], ['inventory'])

    def test_model_failure_stops_answer_without_rule_fallback(self):
        llm = LLM('https://example.invalid/v1', 'k', 'm')
        with mock.patch.object(llm, 'chat', side_effect=OSError('down')):
            a = ask(report(), '钱怎么没到账', llm=llm)
        self.assertEqual(a['mode'], 'unavailable')
        self.assertTrue(a['model_failed'])
        self.assertIn('调用模型功能暂时失效', a['mode_note'])
        self.assertEqual(a['blocks'], [])
        self.assertIsNone(a['summary'])
        self.assertNotIn('down', str(a))

    def test_summary_failure_does_not_present_guessed_blocks(self):
        llm = LLM('https://example.invalid/v1', 'k', 'm')
        with mock.patch.object(llm, 'chat', side_effect=['{"intents":["cash"]}', OSError('secret-token')]):
            a = ask(report(), '钱怎么没到账', llm=llm)
        self.assertTrue(a['model_failed'])
        self.assertEqual(a['blocks'], [])
        self.assertEqual(a['understood'], '')
        self.assertNotIn('secret-token', str(a))

    def test_fully_rejected_summary_is_not_a_successful_model_answer(self):
        llm = LLM('https://example.invalid/v1', 'k', 'm')
        with mock.patch.object(llm, 'chat', side_effect=['{"intents":["cash"]}', '明年增长999999%。']):
            a = ask(report(), '钱怎么没到账', llm=llm)
        self.assertTrue(a['model_failed'])
        self.assertEqual(a['blocks'], [])

    def test_model_summary_passes_through_firewall(self):
        llm = LLM('https://example.invalid/v1', 'k', 'm')
        replies = iter(['{"intents": ["cash"]}', '每元利润只带来 0.23 元现金。明年将暴涨 300%。'])
        with mock.patch.object(llm, 'chat', side_effect=lambda *a, **k: next(replies)):
            a = ask(report(), '钱呢', llm=llm)
        self.assertIn('0.23', a['summary'])
        self.assertNotIn('300', a['summary'])
        self.assertEqual(a['firewall_dropped'], 1)


if __name__ == '__main__':
    unittest.main()
