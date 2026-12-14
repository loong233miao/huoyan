import json
import time
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from fastapi.testclient import TestClient

from app.main import create_app
from test_periodic import Q3, report


class FakeModel:
    enabled = True
    calls = 0
    broken = True

    def chat(self, system, user, **kwargs):
        self.calls += 1
        if self.broken:
            raise OSError('private provider diagnostic')
        pack = json.loads(user)
        source = pack['sources'][0]
        return json.dumps({'findings': [
            {'topic': 'margin', 'driver': 'pricing', 'source_id': source['id'], 'quote': 'invented unsupported quote'},
            {'topic': 'growth', 'driver': 'demand', 'inference': '单季营收同比增长10%。',
             'source_id': source['id'], 'quote': '营业收入下降主要由于客户推迟订单验收交付进度放缓。'},
        ]})


class InterimAITest(unittest.TestCase):
    def test_consent_failure_and_grounded_cached_success(self):
        fake = FakeModel()
        with TemporaryDirectory() as tmp, patch('app.main.LLM.from_env', return_value=fake):
            root = Path(tmp)
            with TestClient(create_app(root / 'reports.db', catalog_path=root / 'catalog.db')) as client:
                data = '\n'.join(e['text'] for e in report('第三季度报告', Q3)['evidence']) + '\n营业收入下降主要由于客户推迟订单验收交付进度放缓。'
                rid = client.post('/api/reports/upload', files={'file': ('quarter.txt', data.encode())}).json()['id']
                route = f'/api/reports/{rid}/interim-analysis'
                self.assertEqual(client.post(route, json={'consent': False}).status_code, 422)
                self.assertEqual(client.post(route, json={'consent': 1}).status_code, 422)
                self.assertIsNone(client.get(route).json()['result'])
                self.assertEqual(fake.calls, 0)

                def run():
                    response = client.post(route, json={'consent': True})
                    self.assertEqual(response.status_code, 200, response.json())
                    for _ in range(100):
                        result = client.get(route).json()
                        if result['job']['status'] != 'running':
                            return result
                        time.sleep(0.02)
                    self.fail('analysis job did not finish')

                failed = run()
                self.assertEqual(failed['job']['status'], 'failed')
                self.assertIsNone(failed['result'])
                self.assertNotIn('private provider diagnostic', str(failed))
                fake.broken = False
                saved = run()
                self.assertEqual(saved['job']['status'], 'done')
                self.assertNotIn('暂时失效', saved['job']['note'])
                self.assertEqual(len(saved['result']['findings']), 1)
                self.assertEqual(saved['result']['findings'][0]['source']['page'], 1)
                self.assertNotIn('增长10%', str(saved['result']))
                self.assertEqual(saved['result']['findings'][0]['facts'][0]['yoy'], '-10.00')
                self.assertEqual(fake.calls, 2)
                self.assertEqual(run()['result'], saved['result'])
                self.assertEqual(fake.calls, 2)
