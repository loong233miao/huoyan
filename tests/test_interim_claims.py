import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from fastapi.testclient import TestClient

from app.llm import LLM
from app.main import create_app
from app.periodic import assess
from test_periodic import H1, Q1, Q3, report


class InterimClaimsTest(unittest.TestCase):
    def test_api_distinguishes_qoq_yoy_and_cumulative_and_links_paired_reports(self):
        with TemporaryDirectory() as tmp, patch('app.main.LLM.from_env', return_value=LLM()), \
                TestClient(create_app(Path(tmp) / 'reports.db', catalog_path=Path(tmp) / 'catalog.db')) as client:
            def upload(name, table):
                data = '\n'.join(e['text'] for e in report(name, table)['evidence']).encode()
                return client.post('/api/reports/upload', files={'file': ('报告.txt', data)}).json()

            q3 = upload('第三季度报告', Q3)
            url = f"/api/reports/{q3['id']}/claim"
            no_basis = client.post(url, json={'text': '本季收入环比下降'}).json()['atoms'][0]
            self.assertEqual(no_basis['verdict'], 'unverifiable')
            self.assertIn('环比', no_basis['detail'])
            q1, half = upload('第一季度报告', Q1), upload('半年度报告', H1)
            text = '单季营收环比下降20%，单季营收同比下降10%，前三季度累计营收同比上涨15%'
            checked = client.post(url, json={'text': text}).json()['atoms']
            self.assertEqual([x['verdict'] for x in checked], ['consistent'] * 3)
            self.assertEqual({p['report_id'] for p in checked[0]['sources']}, {q3['id'], q1['id'], half['id']})
            wrong = client.post(url, json={'text': '前三季度累计收入环比上涨'}).json()['atoms'][0]
            self.assertEqual(wrong['verdict'], 'unverifiable')
            half_result = client.post(f"/api/reports/{half['id']}/claim", json={'text': '营收同比增了16.67%'}).json()['atoms'][0]
            self.assertIn('半年累计', half_result['detail'])
            question = client.post(url, json={'text': '这个季度的营收怎么样？'}).json()['atoms'][0]
            self.assertIn('80.00 元', question['detail'])
            implicit = client.post(url, json={'text': '单季营收环比下降，但同比增长'}).json()['atoms']
            self.assertEqual([x['verdict'] for x in implicit], ['consistent', 'contradicted'])

    def test_nonpositive_basis_and_unsupported_claims(self):
        from app.interim_claims import check_interim_claim

        view = assess(report('半年度报告', H1), [])
        check = lambda text: check_interim_claim(view, text)
        self.assertEqual(check('上半年经营现金流同比改善')['atoms'][0]['verdict'], 'consistent')
        self.assertEqual(check('上半年经营现金流同比增长16.67%')['atoms'][0]['verdict'], 'unverifiable')
        self.assertEqual(check('上半年营收同比增加20元')['atoms'][0]['verdict'], 'contradicted')
        self.assertEqual(check('上半年营收超过200元')['atoms'][0]['verdict'], 'consistent')
        self.assertEqual(check('2024年营收增长')['atoms'][0]['verdict'], 'unverifiable')
        self.assertEqual(check('第二季度净利润同比增长')['atoms'][0]['verdict'], 'unverifiable')
        self.assertEqual(check('第一季度营收增长')['atoms'][0]['verdict'], 'unverifiable')
        self.assertEqual(check('营收上涨说明竞争力增强')['leaps'][0]['id'], 'cause')
        self.assertEqual(check('上半年经营现金流为负')['atoms'][0]['verdict'], 'consistent')
        self.assertEqual(check('上半年经营现金流由正转负')['atoms'][0]['verdict'], 'contradicted')
        self.assertEqual(check('上半年营收同比涨幅不超过20%')['atoms'][0]['verdict'], 'consistent')
        self.assertEqual(check('上半年上年同期营收超过200元')['atoms'][0]['verdict'], 'unverifiable')
        self.assertEqual(check('上半年营收约210元')['atoms'][0]['verdict'], 'consistent')

    def test_deducted_profit_prints_the_earnings_gap(self):
        from app.interim_diagnosis import interim_diagnosis

        q1 = report('第一季度报告', Q1 + '\n归属于上市公司股东的扣除非经常性损益的净利润（元） 8.50 10.00 -15.00%')
        view = assess(q1, [])
        card = next(c for c in interim_diagnosis(view) if c['id'] == 'deducted_profit')
        self.assertIn('扣非归母净利润', card['detail'])
        self.assertIn('高 45.00 个百分点', card['detail'])

    def test_overview_uses_matching_scopes_and_original_pages(self):
        from app.interim_diagnosis import interim_diagnosis

        view = assess(report('第三季度报告', Q3), [report('第一季度报告', Q1, 'q1'), report('半年度报告', H1, 'h1')])
        summary = interim_diagnosis(view)
        growth = next(card for card in summary if card['id'] == 'growth')
        self.assertIn('10.00 个百分点', growth['detail'])
        self.assertEqual(growth['scope'], '单季同比')
        cash = next(card for card in summary if card['id'] == 'cash')
        self.assertEqual(cash['scope'], '单季')
        self.assertIn('3.12 元', cash['detail'])
        self.assertEqual({p['report_id'] for p in cash['sources']}, {'r1', 'h1'})
        self.assertFalse(any(card['id'] == 'balance' for card in summary))
