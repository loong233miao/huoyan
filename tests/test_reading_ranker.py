import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from app.reading_ranker import features, load_weights, topics_for
from app.report_question import retrieve_question
from scripts.train_reading import assess, examples, unique_rows


class ReadingRankerTest(unittest.TestCase):
    def test_screening_is_not_stock_keyword_matching(self):
        self.assertEqual(assess('今天聊美食', '如何做饭。' * 90)[0], '无关')
        self.assertEqual(assess('大盘复盘', '股价上涨，均线突破，K线走势。' * 45)[0], '行情或交易')
        body = '财报里营业收入增长，经营现金流下滑。应收账款增加，账龄拉长时要核对坏账准备和期后回款。' * 8
        self.assertEqual(assess('经营质量', body)[0], '研读')
        self.assertEqual(assess('经营质量', body + '添加微信领取资料')[0], '推广或转载')

    def test_eval_duplicates_never_enter_training(self):
        body = '现金流量表' * 120
        rows = [dict(url='a', body=body, split='train'), dict(url='b', body=body + ' ', split='eval'),
                dict(url='a', body=body + '新', split='train')]
        kept = list(unique_rows(rows))
        self.assertEqual([row['split'] for row in kept], ['eval'])
        self.assertEqual(list(examples(dict(kept[0], decision='研读', kind='article'))), [])

    def test_invalid_weights_do_not_break_existing_search(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / 'ranker.json'
            for value in ['{', 'null', json.dumps({'weights': [[float('nan')]]})]:
                path.write_text(value, encoding='utf-8')
                self.assertIsNone(load_weights(path))
        self.assertFalse(topics_for('明天天气怎么样'))
        self.assertIn('receivables', topics_for('客户欠的钱拖了多久'))
        self.assertTrue(features('应收账款按账龄披露'))

    def test_only_original_pages_and_no_cross_report_data(self):
        report = {'id': 'current', 'evidence': [
            {'page': 3, 'id': 'other', 'text': '关于公司股东的介绍及其任职情况。'},
            {'page': 7, 'id': 'note', 'text': '应收账款按账龄披露，期末余额和坏账准备。'},
            {'page': 8, 'id': 'ocr', 'text': '客户欠的钱拖了多久？应收账款按账龄披露。', 'method': 'ocr'}]}
        with patch('app.report_question.current_weights', return_value=None):
            rows = retrieve_question(report, '客户欠的钱拖了多久')
        self.assertEqual([(row['report_id'], row['page']) for row in rows], [('current', 7)])
        self.assertEqual(retrieve_question(report, '外星飞船'), [])

    def test_learned_ranking_keeps_rule_shortlist_and_orders_sources(self):
        report = {'id': 'current', 'evidence': [
            {'page': page, 'id': str(page), 'text': f'应收账款期末余额披露第{page}项' + ('逾期' if page in (3, 6) else '')}
            for page in range(1, 8)]}
        with patch('app.report_question.current_weights', return_value={'receivables': {'逾期': 4}}):
            hits = retrieve_question(report, '客户欠的钱拖了多久')
        self.assertEqual(hits[0]['page'], 3)
        self.assertEqual(hits[0]['id'], 's1')
        self.assertEqual({row['page'] for row in hits[:5]}, set(range(1, 6)))

    def test_offline_search_api_respects_workspace_and_has_no_provider_call(self):
        from app.main import create_app
        with tempfile.TemporaryDirectory() as temp, patch('app.llm.LLM.chat', side_effect=AssertionError):
            with TestClient(create_app(Path(temp) / 'reports.db', catalog_path=Path(temp) / 'catalog.db')) as client:
                report = client.post('/api/reports/demo').json()
                response = client.post('/api/reports/' + report['id'] + '/passages', json={'text': '营业收入'})
                self.assertEqual(response.status_code, 200)
                self.assertTrue(response.json()['sources'])
                self.assertTrue(all(row['report_id'] == report['id'] for row in response.json()['sources']))
                self.assertEqual(client.post('/api/reports/unknown/passages', json={'text': '存货'}).status_code, 404)
                self.assertEqual(client.post('/api/reports/' + report['id'] + '/passages', json={'text': '  '}).status_code, 422)
