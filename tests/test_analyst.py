import json
import re
import unittest
from unittest import mock

from app.analyst import AnalystLimit, AnalystService, analysis_for, clean, fact_pack, local_analysis, pack_key
from app.llm import LLM
from test_narrative import report

HOMEWORK = re.compile(r'请(?:您|你)?(?:核实|核查|查阅|确认)|自行核实|进一步核实|怎么验证|反证')


def enabled():
    return LLM('https://example.invalid/v1', 'k', 'm')


class LocalAnalysisTest(unittest.TestCase):
    def test_every_topic_has_a_conclusion_and_no_homework(self):
        result = local_analysis(report())
        self.assertEqual(result['mode'], 'local')
        self.assertEqual([t['id'] for t in result['topics']], ['growth', 'cash', 'receivables', 'inventory', 'margin', 'nonrecurring'])
        text = json.dumps(result, ensure_ascii=False)
        self.assertIsNone(HOMEWORK.search(text))
        self.assertNotRegex(text, r'买入|卖出|目标价|造假')
        for t in result['topics']:
            self.assertTrue(t['verdict'])

    def test_expansion_pattern_explains_the_essence(self):
        result = local_analysis(report())
        topics = {t['id']: t for t in result['topics']}
        # revenue +179%, profit +312%, 0.23 yuan cash per yuan profit, receivables and inventory outrun revenue.
        self.assertEqual(topics['growth']['tone'], 'positive')
        self.assertEqual(topics['cash']['tone'], 'watch')
        self.assertIn('0.23', topics['cash']['verdict'])
        self.assertEqual(topics['inventory']['tone'], 'watch')
        self.assertEqual(result['pattern'], '扩张型增长')
        self.assertTrue(result['watchlist'])
        self.assertTrue(any('管理层' in a for a in topics['receivables']['analysis']), 'partial explanation is interpreted, not handed back')

    def test_margin_squeeze_and_profit_lag(self):
        r = report()
        r['diagnosis']['facts'][1]['current'] = '110'
        r['diagnosis']['indicators'] = [{'id': 'gross_margin', 'current': '25', 'previous': '30', 'change_pp': '-5'},
                                        {'id': 'expense_ratio', 'current': '15', 'previous': '12', 'change_pp': '3'}]
        topics = {t['id']: t for t in local_analysis(r)['topics']}
        self.assertEqual(topics['growth']['tone'], 'watch')
        self.assertIn('增收不增利', topics['growth']['verdict'])
        self.assertIn('毛利率下降 5.00', ''.join(topics['growth']['analysis']))
        self.assertEqual(topics['margin']['tone'], 'watch')
        self.assertEqual(local_analysis(r)['pattern'], '增收不增利')

    def test_missing_data_is_insufficient_not_zero(self):
        topics = {t['id']: t for t in local_analysis(report())['topics']}
        self.assertEqual(topics['nonrecurring']['tone'], 'insufficient')
        self.assertIn('不把缺失当作零', topics['nonrecurring']['verdict'])

    def test_no_diagnosis_no_analysis(self):
        self.assertIsNone(local_analysis({'evidence': []}))


class CleanTest(unittest.TestCase):
    def test_blocks_invented_numbers_market_fraud_and_homework(self):
        text = '利润含金量偏低。建议买入。增长 999%。存在造假嫌疑。请您自行核实应收账龄。下一期看现金比例能否回升。'
        out = clean(text, ['0.23'], 200)
        self.assertEqual(out, '利润含金量偏低。')


class AnalystServiceTest(unittest.TestCase):
    def test_semantic_disclosures_ground_analysis_and_invalidate_cache(self):
        r = report()
        pack = fact_pack(r)
        self.assertIn('semantic', pack)
        s = next(s for s in pack['semantic']['sources'] if s['topic'] == 'inventory')
        reply = json.loads(self.reply())
        reply['disclosures'] = [{'topic': 'inventory', 'source_id': s['id'],
                                 'quote': '公司综合考虑在手及预期订单和备货周期，报告期备货增加。',
                                 'reading': '年报将存货增加解释为订单备货，但预期订单不等于已兑现收入。', 'relation': 'context'}]
        llm = enabled()
        with mock.patch.object(llm, 'chat', return_value=json.dumps(reply, ensure_ascii=False)) as chat:
            result, key = AnalystService().run(r, llm)
        self.assertEqual(chat.call_count, 1)
        self.assertEqual(result['semantic']['status'], 'completed')
        self.assertEqual(result['semantic']['disclosures'][0]['page'], 23)
        inventory = next(t for t in result['topics'] if t['id'] == 'inventory')
        self.assertTrue(any('预期订单' in x for x in inventory['analysis']))
        self.assertTrue(any(e['tag'] == '原文' for e in inventory['evidence']))
        r['ai_analysis'] = {'key': key, 'result': result}
        self.assertEqual(analysis_for(r)['mode'], 'model')
        r['evidence'].append({'id': 'p100', 'page': 100, 'text': '新的收入结构说明。'})
        self.assertEqual(analysis_for(r)['mode'], 'local')

    def test_forged_disclosures_do_not_become_semantic_facts(self):
        body = json.loads(self.reply())
        body['disclosures'] = [{'topic': 'inventory', 'source_id': 'ghost', 'quote': '公司订单全部兑现。', 'reading': '因此不存在存货风险。'}]
        llm = enabled()
        with mock.patch.object(llm, 'chat', return_value=json.dumps(body)):
            result, key = AnalystService().run(report(), llm)
        self.assertEqual(result['semantic']['status'], 'no_valid_evidence')
        self.assertEqual(result['semantic']['disclosures'], [])

    def test_narrative_disclosures_work_without_comparable_metrics(self):
        r = report(pages=[(20, '管理层讨论与分析。营业收入增长主要由于高端产品交付增加。')])
        r['diagnosis'] = {'facts': [], 'indicators': []}
        r['bridge'] = {}
        s = next(s for s in fact_pack(r)['semantic']['sources'] if s['topic'] == 'growth')
        reply = {'topics': [], 'disclosures': [{'topic': 'growth', 'source_id': s['id'],
                 'quote': '营业收入增长主要由于高端产品交付增加。', 'reading': '公司将收入增长归因于产品交付，未取得两期金额，暂不能量化贡献。'}]}
        llm = enabled()
        with mock.patch.object(llm, 'chat', return_value=json.dumps(reply)):
            result, key = AnalystService().run(r, llm)
        self.assertIsNotNone(key)
        self.assertEqual(result['semantic']['status'], 'completed')
        self.assertTrue(all(t['tone'] == 'insufficient' for t in result['topics']))

    def reply(self, **extra):
        body = {'pattern': '扩张型增长', 'headline': '规模扩张靠库存和客户账期垫资，现金尚未跟上。',
                'topics': [{'id': 'cash', 'verdict': '每 1 元净利润只带来 0.23 元经营现金，资金被存货占用。',
                            'analysis': '这是备货驱动的扩张。目标价 100 元。增长 777%。',
                            'suggestions': ['下一期比例回到 0.8 以上说明需求兑现。', '建议减持。']},
                           {'id': 'nonrecurring', 'verdict': '主业很扎实。'},
                           {'id': 'ghost', 'verdict': '不存在的主题'}],
                'watchlist': ['存货增速能否回落。', '股价可能下跌。']}
        body.update(extra)
        return json.dumps(body, ensure_ascii=False)

    def test_model_output_is_validated_and_grounded(self):
        llm = enabled()
        with mock.patch.object(llm, 'chat', return_value=self.reply()) as chat:
            result, key = AnalystService().run(report(), llm)
        self.assertEqual(chat.call_count, 1)
        self.assertLess(len(chat.call_args.args[1]), 26000)
        self.assertTrue(key)
        self.assertEqual(result['mode'], 'model')
        topics = {t['id']: t for t in result['topics']}
        self.assertEqual(topics['cash']['source'], 'model')
        self.assertEqual(topics['cash']['analysis'], ['这是备货驱动的扩张。'])
        self.assertEqual(topics['cash']['suggestions'], [])
        self.assertEqual(topics['nonrecurring']['source'], 'local', 'no reading where the program has no data')
        text = json.dumps([result['topics'], result['watchlist'], result['headline']], ensure_ascii=False)
        self.assertNotRegex(text, r'777|目标价|减持|股价|不存在的主题')
        self.assertEqual(result['watchlist'], [])
        self.assertTrue(topics['cash']['evidence'], 'computed evidence lines stay program-owned')

    def test_failures_fall_back_to_local_without_secrets(self):
        llm = enabled()
        for effect in (OSError('secret-token'), None):
            with mock.patch.object(llm, 'chat', side_effect=effect, return_value='not json'):
                result, key = AnalystService().run(report(), llm)
            self.assertIsNone(key)
            self.assertEqual(result['mode'], 'local')
            self.assertTrue(result['model_failed'])
            self.assertNotIn('secret-token', json.dumps(result))

    def test_disabled_model_never_calls(self):
        llm = LLM()
        with mock.patch.object(llm, 'chat') as chat:
            result, key = AnalystService().run(report(), llm)
        chat.assert_not_called()
        self.assertIsNone(key)
        self.assertEqual(result['mode'], 'local')

    def test_rate_limit_and_single_flight(self):
        service = AnalystService(limit=1)
        llm = enabled()
        saved = []
        with mock.patch.object(llm, 'chat', return_value=self.reply()):
            service.start('a', report(), llm, lambda r, k: saved.append(k), background=False)
            with self.assertRaises(AnalystLimit):
                service.start('b', report(), llm, lambda r, k: None, background=False)
        self.assertEqual(service.job('a')['status'], 'done')
        self.assertEqual(len(saved), 1)

    def test_stored_result_is_reused_only_for_the_same_facts(self):
        r = report()
        llm = enabled()
        with mock.patch.object(llm, 'chat', return_value=self.reply()):
            result, key = AnalystService().run(r, llm)
        r['ai_analysis'] = {'key': key, 'result': result}
        self.assertEqual(analysis_for(r)['mode'], 'model')
        self.assertTrue(analysis_for(r)['cached'])
        r['diagnosis']['facts'][0]['current'] = '300'
        self.assertEqual(analysis_for(r)['mode'], 'local')
        self.assertEqual(pack_key(fact_pack(r)), pack_key(fact_pack(r)))


if __name__ == '__main__':
    unittest.main()
