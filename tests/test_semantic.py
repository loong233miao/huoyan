import json
import unittest

from app.semantic import retrieve, validate_disclosures


def annual():
    return {'evidence': [
        {'id': 'p1', 'page': 1, 'text': '目录 营业收入 存货 毛利率 客户 风险'},
        {'id': 'p20', 'page': 20, 'text': '管理层讨论与分析。营业收入增长主要由于高端产品交付增加，产品结构改善带动毛利率提升。'},
        {'id': 'p90', 'page': 90, 'text': '存货会计政策：按成本与可变现净值孰低计量。'},
        {'id': 'p91', 'page': 91, 'text': '财务报表附注。' + '无关段落。' * 2200 + '存货增加主要系订单交付前备货增加。期末存货跌价准备有所增加。'}]}


class SemanticTest(unittest.TestCase):
    def test_retrieves_disclosures_beyond_page_start_and_bounds_context(self):
        pack = retrieve(annual())
        self.assertEqual(pack['pages_scanned'], 4)
        self.assertLessEqual(sum(len(s['text']) for s in pack['sources']), 18000)
        self.assertTrue(any('订单交付前' in s['text'] for s in pack['sources']))
        self.assertEqual(next(s for s in pack['sources'] if s['topic'] == 'growth')['page'], 20)
        self.assertFalse(any(s['page'] == 1 for s in pack['sources']))
        self.assertFalse(any(s['page'] == 90 for s in pack['sources']))

    def test_validates_contiguous_quotes_and_program_owned_pages(self):
        pack = retrieve(annual())
        s = next(s for s in pack['sources'] if s['topic'] == 'inventory' and '订单交付前' in s['text'])
        row = {'topic': 'inventory', 'source_id': s['id'], 'page': 999,
               'quote': '存货增加主要系订单交付前备货增加。', 'reading': '公司将增加归因于备货，不能据此证明订单最终兑现。', 'relation': 'context'}
        result = validate_disclosures([row, row, dict(row, quote='不存在的订单金额很多。'),
                                       dict(row, source_id='p20'), dict(row, topic='cash'),
                                       dict(row, quote='存货增加主要系跌价准备有所增加。')], pack, [])
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0]['page'], 91)
        self.assertEqual(result[0]['evidence_id'], 'p91')
        self.assertEqual(result[0]['relation'], 'context')
        self.assertNotIn('999', json.dumps(result))

    def test_reading_filters_invented_numbers_and_homework(self):
        pack = retrieve(annual())
        s = next(s for s in pack['sources'] if s['topic'] == 'growth')
        row = {'topic': 'growth', 'source_id': s['id'], 'quote': '营业收入增长主要由于高端产品交付增加',
               'reading': '增长999%。请您自行核实。交付改善支持收入扩张。', 'relation': 'support'}
        out = validate_disclosures([row], pack, [])
        self.assertEqual(out[0]['reading'], '交付改善支持收入扩张。')
        self.assertEqual(validate_disclosures('bad', pack, []), [])
        self.assertEqual(validate_disclosures([None, {'topic': []}], pack, []), [])

    def test_empty_and_source_change(self):
        self.assertEqual(retrieve({'evidence': []})['sources'], [])
        first = retrieve(annual())
        changed = annual()
        changed['evidence'][1]['text'] += '产品结构出现新的变化。'
        self.assertNotEqual(first['source_digest'], retrieve(changed)['source_digest'])

    def test_saved_reading_reaches_api_export_and_question(self):
        import tempfile
        from pathlib import Path
        from unittest.mock import patch
        from fastapi.testclient import TestClient
        from app.analyst import AnalystService, fact_pack
        from app.llm import LLM
        from app.main import Store, create_app, parse_upload
        from test_diagnosis import KEY, INCOME, BALANCE
        r = parse_upload(('\n'.join((KEY, INCOME, BALANCE)) + '\n公司综合考虑在手及预期订单和备货周期，报告期备货增加。').encode(), 'annual.txt')
        source = next(s for s in fact_pack(r)['semantic']['sources'] if s['topic'] == 'inventory')
        reply = {'topics': [], 'disclosures': [{'topic': 'inventory', 'source_id': source['id'],
                 'quote': '公司综合考虑在手及预期订单和备货周期，报告期备货增加。',
                 'reading': '公司解释属于预期订单备货，不能据此证明最终交付。'}]}
        llm = LLM('https://example.invalid', 'key', 'mock')
        with patch.object(llm, 'chat', return_value=json.dumps(reply)):
            result, key = AnalystService().run(r, llm)
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'r.db'
            store = Store(path)
            store.save(r)
            # Load upgrades before generating the cache key.
            r = store.get(r['id'])
            from app.analyst import pack_key
            store.set_analysis(r['id'], {'key': pack_key(fact_pack(r)), 'result': result})
            with patch('app.main.LLM.from_env', return_value=LLM()), TestClient(create_app(path)) as client:
                base = '/api/reports/' + r['id']
                self.assertEqual(client.get(base + '/analysis').json()['analysis']['semantic']['status'], 'completed')
                self.assertIn('正文与附注研读', client.get(base + '/export?format=md').text)
                self.assertIn('预期订单备货', client.post(base + '/ask', json={'text': '库存是不是太多', 'intent': 'inventory'}).text)


if __name__ == '__main__':
    unittest.main()
