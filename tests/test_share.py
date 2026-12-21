import base64
import json
import sqlite3
import tempfile
import unittest
from unittest import mock
from contextlib import closing
from pathlib import Path

from starlette.testclient import TestClient

from app.sharing import create_shared_app
from app.llm import LLM


class SharingTest(unittest.TestCase):
    def setUp(self):
        self.enterContext(mock.patch('app.main.LLM.from_env', return_value=LLM()))
        self.enterContext(mock.patch('urllib.request.urlopen', side_effect=AssertionError('Unexpected provider request in sharing tests')))
        self.temp = tempfile.TemporaryDirectory()
        self.config = Path(self.temp.name) / 'share.json'
        self.config.write_text(json.dumps({'username': 'huoyan', 'password': 'test-secret-password',
                                          'hostname': 'demo.trycloudflare.com'}))
        self.db = Path(self.temp.name) / 'share.db'
        self.catalog = Path(self.temp.name) / 'catalog.db'
        from app.catalog import Catalog
        self.enterContext(mock.patch('app.main.Catalog', return_value=Catalog(self.catalog)))
        self.app = create_shared_app(self.db, self.config)
        self.client = TestClient(self.app, base_url='https://demo.trycloudflare.com')

    def tearDown(self):
        self.client.close()
        self.temp.cleanup()

    def auth(self):
        return {'Authorization': 'Basic ' + base64.b64encode(b'huoyan:test-secret-password').decode()}

    def test_all_routes_are_protected(self):
        for path in ('/', '/api/reports', '/static/app.js', '/docs', '/api/reports/x/source'):
            r = self.client.get(path)
            self.assertEqual(r.status_code, 401, path)
            self.assertIn('Basic', r.headers['www-authenticate'])
            self.assertEqual(r.headers['cache-control'], 'no-store')

    def test_valid_login_and_invalid_login(self):
        self.assertEqual(self.client.get('/api/reports', headers=self.auth()).status_code, 200)
        for credential in ('garbage', 'Basic @@@', 'Basic ' + base64.b64encode(b'huoyan:wrong').decode()):
            self.assertEqual(self.client.get('/api/reports', headers={'Authorization': credential}).status_code, 401)

    def test_external_host_is_validated_before_forwarding(self):
        self.assertEqual(self.client.get('/api/reports', headers=self.auth() | {'Host': 'evil.example'}).status_code, 400)
        self.assertEqual(self.client.get('/api/reports', headers=self.auth() | {'Host': 'another.trycloudflare.com'}).status_code, 400)

    def test_same_origin_upload_and_cross_origin_block(self):
        url = '/api/reports/upload'
        self.client.get('/api/reports', headers=self.auth())
        r = self.client.post(url, headers=self.auth() | {'Origin': 'https://demo.trycloudflare.com'},
                             files={'file': ('share.txt', b'public example text')})
        self.assertEqual(r.status_code, 200, r.text)
        rid = r.json()['id']
        self.assertEqual(self.client.delete('/api/reports/' + rid, headers=self.auth() | {'Origin': 'https://evil.example'}).status_code, 403)
        self.assertEqual(len(self.client.get('/api/reports', headers=self.auth()).json()), 1)
        self.assertEqual(self.client.delete('/api/reports/' + rid, headers=self.auth() | {'Sec-Fetch-Site': 'cross-site'}).status_code, 403)

    def test_missing_config_fails_closed(self):
        self.config.unlink()
        self.assertEqual(self.client.get('/api/reports', headers=self.auth()).status_code, 503)

    def test_custom_password_rotation(self):
        cfg = json.loads(self.config.read_text())
        cfg['password'] = 'teamtest9'
        self.config.write_text(json.dumps(cfg))
        new_auth = {'Authorization': 'Basic ' + base64.b64encode(b'huoyan:teamtest9').decode()}
        self.assertEqual(self.client.get('/api/reports', headers=new_auth).status_code, 200)
        self.assertEqual(self.client.get('/api/reports', headers=self.auth()).status_code, 401)
        cfg['password'] = 'short'
        self.config.write_text(json.dumps(cfg))
        self.assertEqual(self.client.get('/api/reports', headers=new_auth).status_code, 503)

    def test_config_reload_and_report_source_remain_protected(self):
        cfg = json.loads(self.config.read_text())
        cfg['hostname'] = 'new.trycloudflare.com'
        self.config.write_text(json.dumps(cfg))
        self.assertEqual(self.client.get('/api/reports', headers=self.auth()).status_code, 400)
        headers = self.auth() | {'Host': cfg['hostname']}
        self.client.get('/api/reports', headers=headers)
        r = self.client.post('/api/reports/upload', headers=headers, files={'file': ('public.txt', b'public text')})
        self.assertEqual(r.status_code, 200)
        rid = r.json()['id']
        self.assertEqual(self.client.get(f'/api/reports/{rid}/source', headers={'Host': cfg['hostname']}).status_code, 401)
        response = self.client.get(f'/api/reports/{rid}/source', headers=headers)
        self.assertEqual(response.content, b'public text')
        self.assertEqual(response.headers['cache-control'], 'no-store')

    def test_prepare_preserves_legacy_database_and_does_not_copy_local_reports(self):
        from scripts import share_state
        root = Path(self.temp.name) / 'project'
        (root / 'data/runtime').mkdir(parents=True)
        source_path = root / 'data/runtime/reports.db'
        with closing(sqlite3.connect(source_path)) as db, db:
            db.execute('CREATE TABLE sample (value TEXT)')
            db.execute("INSERT INTO sample VALUES ('original')")
        old_root, old_runtime = share_state.ROOT, share_state.RUNTIME
        try:
            share_state.ROOT = root
            share_state.RUNTIME = root / 'data/runtime/sharing'
            copy_path = share_state.RUNTIME / 'reports.db'
            share_state.prepare()
            self.assertFalse(copy_path.exists())
            with closing(sqlite3.connect(copy_path)) as copy:
                copy.execute('CREATE TABLE legacy (value TEXT)')
                copy.execute("INSERT INTO legacy VALUES ('legacy')")
                copy.commit()
            share_state.prepare()
            with closing(sqlite3.connect(copy_path)) as copy, closing(sqlite3.connect(source_path)) as original:
                self.assertEqual(copy.execute('SELECT value FROM legacy').fetchone()[0], 'legacy')
                self.assertEqual(original.execute('SELECT value FROM sample').fetchone()[0], 'original')
        finally:
            share_state.ROOT, share_state.RUNTIME = old_root, old_runtime

    def test_report_routes_and_comparison_are_scoped_to_the_visitor(self):
        auth = self.auth()
        first = self.client.get('/api/reports', headers=auth)
        self.assertEqual(first.json(), [])
        cookie = first.headers['set-cookie'].lower()
        for attr in ('httponly', 'secure', 'samesite=lax', 'max-age='):
            self.assertIn(attr, cookie)
        own = self.client.post('/api/reports/upload', headers=auth, files={'file': ('visitor.txt', b'private analysis input')})
        self.assertEqual(own.status_code, 200, own.text)
        rid = own.json()['id']
        root = f'/api/reports/{rid}'
        with TestClient(self.app, base_url=str(self.client.base_url), headers=auth) as teammate:
            self.assertEqual(teammate.get('/api/reports').json(), [])
            self.assertNotEqual(teammate.cookies, self.client.cookies)
            other = teammate.post('/api/reports/demo').json()['id']
            for suffix in ('', '/source', '/export?format=json', '/pages/1.png', '/evidence/e1', '/company-brief', '/changes', '/review', '/analysis', '/interim-analysis', '/question', f'/question/jobs/{"0" * 32}'):
                with self.subTest(suffix=suffix):
                    self.assertEqual(teammate.get(root + suffix).status_code, 404)
            for method, suffix, body in [('DELETE', '', None), ('PUT', '/inputs', {'metrics': [], 'claims': []}),
                                         ('POST', '/automatic', None), ('POST', '/analyze', None),
                                         ('POST', '/claim', {'text': '财报分析'}),
                                         ('POST', '/question', {'text': '财报分析', 'consent': True}),
                                         *[('POST', p, {'consent': True}) for p in ('/review', '/analysis', '/interim-analysis')]]:
                with self.subTest(method=method, suffix=suffix):
                    self.assertEqual(teammate.request(method, root + suffix, json=body).status_code, 404)
            self.assertEqual(teammate.get(f'/api/compare?ids={other},{rid}').status_code, 404)
            self.assertEqual([r['id'] for r in teammate.get('/api/reports').json()], [other])
        self.assertEqual(self.client.get(root + '/source', headers=auth).content, b'private analysis input')
        self.assertEqual(self.client.get(root + '/evidence/e1', headers=auth).json()['evidence'][0]['text'], 'private analysis input')
        self.assertEqual(self.client.get(root + '/export?format=json', headers=auth).status_code, 200)
        self.assertEqual([r['id'] for r in self.client.get('/api/reports', headers=auth).json()], [rid])

    def test_guest_cookie_survives_restart_and_invalid_cookie_does_not_write(self):
        auth = self.auth()
        self.assertEqual(self.client.post('/api/reports/demo', headers=auth).status_code, 428)
        self.assertIn('workspace', self.client.get('/api/status', headers=auth).json())
        self.client.get('/api/reports', headers=auth)
        rid = self.client.post('/api/reports/demo', headers=auth).json()['id']
        with TestClient(create_shared_app(self.db, self.config), base_url=str(self.client.base_url),
                        headers=auth, cookies=self.client.cookies) as resumed:
            self.assertEqual([r['id'] for r in resumed.get('/api/reports').json()], [rid])
            self.assertNotIn('set-cookie', resumed.get('/api/reports').headers)
            name, signed = next(iter(resumed.cookies.items()))
            bad = signed.rsplit('.', 1)[0] + '.' + '0' * 64
            self.assertEqual(resumed.post('/api/reports/demo', headers={'Cookie': f'{name}={bad}'}).status_code, 428)

    def test_catalog_import_marker_is_private_but_catalog_is_shared(self):
        from app.catalog import Catalog
        from app.main import Store
        from test_catalog import annual

        catalog = Catalog(self.catalog)
        catalog.save('q3', [annual(12, '2026年三季度报告', '2026-10-30', '002685', '华东重机')], {}, kind='q3')
        auth = self.auth()
        self.client.get('/api/reports', headers=auth)
        rid = self.client.post('/api/reports/demo', headers=auth).json()['id']
        # Attach an official disclosure ID without network/download in this fixture.
        with Store(self.db).connection() as db:
            row = db.execute('SELECT body FROM reports WHERE id=?', (rid,)).fetchone()
            report = json.loads(row[0]) | {'disclosure': {'id': '12'}}
            db.execute('UPDATE reports SET body=? WHERE id=?', (json.dumps(report), rid))
        path = '/api/market/catalog?kind=q3&q=002685'
        own = self.client.get(path, headers=auth).json()['rows'][0]
        self.assertEqual(own['report_id'], rid)
        with TestClient(self.app, base_url=str(self.client.base_url), headers=auth) as teammate:
            public = teammate.get(path).json()['rows'][0]
            self.assertEqual(public['id'], own['id'])
            self.assertIsNone(public['report_id'])
            teammate.get('/api/reports')
            self.assertIsNone(teammate.get(path).json()['rows'][0]['report_id'])

    def test_period_pairing_uses_only_reports_from_the_same_workspace(self):
        from test_periodic import report, Q3, H1, Q1

        def upload(client, name, table):
            r = report(name, table)
            data = '\n'.join(e['text'] for e in r['evidence'])
            res = client.post('/api/reports/upload', headers=self.auth(), files={'file': (f'{name}.txt', data.encode())})
            self.assertEqual(res.status_code, 200, res.text)
            return res.json()['id']

        self.client.get('/api/reports', headers=self.auth())
        q3 = upload(self.client, '第三季度报告', Q3)
        with TestClient(self.app, base_url=str(self.client.base_url), headers=self.auth()) as teammate:
            teammate.get('/api/reports')
            upload(teammate, '第一季度报告', Q1)
            upload(teammate, '半年度报告', H1)
        path = f'/api/reports/{q3}'
        self.assertIsNone(self.client.get(path, headers=self.auth()).json()['interim_view']['rows'][0]['qoq'])
        upload(self.client, '第一季度报告', Q1)
        upload(self.client, '半年度报告', H1)
        self.assertEqual(self.client.get(path, headers=self.auth()).json()['interim_view']['rows'][0]['qoq'], '-20.00')


if __name__ == '__main__':
    unittest.main()
