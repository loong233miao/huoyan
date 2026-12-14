import io
import json
import sqlite3
from contextlib import closing
import tempfile
import unittest
from unittest import mock
from pathlib import Path

from fastapi.testclient import TestClient
from pypdf import PdfWriter
from pypdf.generic import DictionaryObject, NameObject, DecodedStreamObject

from app.main import create_app
from app.llm import LLM


class ApiTest(unittest.TestCase):
    def setUp(self):
        self.model_loader = self.enterContext(mock.patch('app.main.LLM.from_env', return_value=LLM()))
        self.network = self.enterContext(mock.patch('urllib.request.urlopen', side_effect=AssertionError('Unexpected provider request in API tests')))
        self.tmp = tempfile.TemporaryDirectory()
        self.client = TestClient(create_app(Path(self.tmp.name) / "reports.db"))

    def tearDown(self):
        self.client.close()
        self.tmp.cleanup()

    def demo(self):
        response = self.client.post("/api/reports/demo")
        self.assertEqual(response.status_code, 200)
        return response.json()

    def test_status_is_honest(self):
        status = self.client.get("/api/status").json()
        self.assertFalse(status["agentarts_connected"])
        self.assertFalse(status["model_connected"])
        self.assertFalse(status['model_configured'])
        self.assertIn('evidence_review', status)

    def test_configured_model_does_not_imply_live_connectivity_or_get_calls(self):
        llm = LLM('https://example.invalid/v1', 'private-key', 'm')
        with mock.patch('app.main.LLM.from_env', return_value=llm), mock.patch.object(llm, 'chat', return_value='{"selections":[]}') as chat:
            with TestClient(create_app(Path(self.tmp.name) / 'configured.db')) as client:
                status = client.get('/api/status').json()
                self.assertTrue(status['model_configured'])
                self.assertFalse(status['model_connected'])
                r = client.post('/api/reports/upload', files={'file': ('a.txt', '研发薪酬股份支付增加。'.encode())}).json()
                base = f'/api/reports/{r["id"]}'
                client.get(base)
                client.get(base + '/review')
                self.assertEqual(client.post(base + '/review', json={}).status_code, 422)
                self.assertEqual(client.post(base + '/review', json={'consent': False}).status_code, 422)
                chat.assert_not_called()
                first = client.post(base + '/review', json={'consent': True}).json()
                second = client.post(base + '/review', json={'consent': True}).json()
                self.assertEqual(first['mode'], 'model')
                self.assertTrue(second['cached'])
                self.assertEqual(chat.call_count, 1)

    def test_analysis_is_local_by_default_and_model_result_persists(self):
        from test_diagnosis import KEY, INCOME, BALANCE
        text = '\n'.join((KEY, INCOME, BALANCE)).encode()
        r = self.client.post('/api/reports/upload', files={'file': ('d.txt', text)}).json()
        base = f'/api/reports/{r["id"]}'
        full = self.client.get(base).json()
        self.assertEqual(full['analysis']['mode'], 'local')
        self.assertEqual(len(full['analysis']['topics']), 6)
        self.assertNotIn('ai_analysis', full)
        self.assertEqual(self.client.post(base + '/analysis', json={'consent': False}).status_code, 422)
        local = self.client.post(base + '/analysis', json={'consent': True}).json()
        self.assertEqual(local['analysis']['mode'], 'local')
        self.network.assert_not_called()
        llm = LLM('https://example.invalid/v1', 'private-key', 'm')
        reply = json.dumps({'pattern': '稳健增长', 'headline': '收入与利润同步。',
                            'topics': [{'id': 'growth', 'verdict': '增长扎实。', 'analysis': '规模效应释放。', 'suggestions': ['看下一期利润率。']}]},
                           ensure_ascii=False)
        db = Path(self.tmp.name) / 'reports.db'
        with mock.patch('app.main.LLM.from_env', return_value=llm), mock.patch.object(llm, 'chat', return_value=reply) as chat, \
                mock.patch('app.analyst.threading.Thread') as thread:
            thread.side_effect = lambda target, daemon: mock.Mock(start=target)
            with TestClient(create_app(db)) as client:
                self.assertEqual(client.get(base + '/analysis').json()['analysis']['mode'], 'local')
                chat.assert_not_called()
                started = client.post(base + '/analysis', json={'consent': True}).json()
                self.assertEqual(started['job']['status'], 'done')
                again = client.post(base + '/analysis', json={'consent': True}).json()
                self.assertEqual(again['analysis']['mode'], 'model')
                self.assertTrue(again['analysis']['cached'])
                self.assertEqual(client.get(base).json()['analysis']['mode'], 'model')
                self.assertNotIn('private-key', json.dumps(client.get(base).json()))
                self.assertIn('AI 分析师', client.get(base + '/export?format=md').text)
            self.assertEqual(chat.call_count, 1)

    def test_review_is_local_by_default_and_ai_requires_consent(self):
        r = self.client.post('/api/reports/upload', files={'file': ('public.txt', '研发费用 薪酬及股份支付增加。'.encode())}).json()
        local = self.client.get(f'/api/reports/{r["id"]}/review')
        self.assertEqual(local.status_code, 200)
        self.assertEqual(local.json()['mode'], 'local')
        self.network.assert_not_called()
        self.assertEqual(self.client.post(f'/api/reports/{r["id"]}/review', json={'consent': False}).status_code, 422)
        ai = self.client.post(f'/api/reports/{r["id"]}/review', json={'consent': True})
        self.assertEqual(ai.status_code, 200)
        self.assertEqual(ai.json()['mode'], 'local')
        self.network.assert_not_called()

    def test_general_question_in_claim_tab_is_answered_not_zero_scored(self):
        r = self.client.post('/api/reports/upload', files={'file': ('public.txt', b'public report')}).json()
        response = self.client.post(f'/api/reports/{r["id"]}/claim', json={'text': '适合投资吗'})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['kind'], 'answer')
        self.assertEqual(response.json()['answer']['intents'][0], 'market')
        self.assertTrue(response.json()['answer']['blocks'])

    def test_metric_questions_are_not_scored_as_assertions(self):
        r = self.client.post('/api/reports/upload', files={'file': ('a.txt', b'public report')}).json()
        for text in ('现金为什么没到账？', '毛利率为什么下降？', '应收这么多正常吗'):
            with self.subTest(text=text):
                response = self.client.post(f'/api/reports/{r["id"]}/claim', json={'text': text})
                self.assertEqual(response.json().get('kind'), 'answer')

    def test_private_model_settings_are_not_loaded_in_api_tests(self):
        self.model_loader.assert_called_once()
        report = self.client.post('/api/reports/upload', files={'file': ('public.txt', b'public example')}).json()
        result = self.client.post(f'/api/reports/{report["id"]}/ask', json={'text': '钱怎么没到账'})
        self.assertEqual(result.status_code, 200)
        self.assertEqual(result.json()['mode'], 'rules')
        self.network.assert_not_called()

    def test_upload_builds_profile_and_compare_uses_stored_facts(self):
        from test_diagnosis import KEY, INCOME, BALANCE
        from test_profile import COVER, CH3, CH8
        text = '\n'.join((COVER, KEY, INCOME, BALANCE, CH3, CH8))
        first = self.client.post('/api/reports/upload', files={'file': ('a.txt', text.encode())}).json()
        second = self.client.post('/api/reports/upload', files={'file': ('b.txt', b'no numbers here')}).json()
        self.assertEqual(first['profile']['code']['value'], '300308')
        self.assertEqual(first['profile']['audit']['value'], '标准的无保留意见')
        listed = {r['id']: r for r in self.client.get('/api/reports').json()}
        self.assertEqual(listed[first['id']]['profile']['short_name']['value'], '中际旭创')
        self.assertEqual(listed[first['id']]['search_initials'], ['zjxc'])
        self.assertNotIn('evidence', listed[first['id']])
        result = self.client.get(f'/api/compare?ids={first["id"]},{second["id"]}')
        self.assertEqual(result.status_code, 200)
        rows = {r['id']: r for r in result.json()['rows']}
        values = rows['revenue']['values']
        self.assertEqual(len(values), 2)
        self.assertIn(None, values)
        self.assertEqual(self.client.get('/api/compare?ids=' + first['id']).status_code, 422)
        self.assertEqual(self.client.get(f'/api/compare?ids={first["id"]},missing').status_code, 404)
        md = self.client.get(f'/api/reports/{first["id"]}/export?format=md').text
        self.assertIn('报告概况', md)
        self.assertIn('300308', md)

    def test_upload_builds_bridge_claim_check_and_changes(self):
        from test_diagnosis import KEY, INCOME, BALANCE
        from test_profile import COVER, CH8
        from test_bridge import PAGE1, PAGE2
        text = '\n'.join((COVER, KEY, INCOME, BALANCE, CH8, PAGE1, PAGE2))
        r = self.client.post('/api/reports/upload', files={'file': ('a.txt', text.encode())}).json()
        self.assertEqual(r['bridge']['status'], 'balanced')
        self.assertIn('利润→现金对账单', self.client.get(f'/api/reports/{r["id"]}/export?format=md').text)
        listed = {x['id']: x for x in self.client.get('/api/reports').json()}
        self.assertEqual(listed[r['id']]['bridge']['status'], 'balanced')
        self.assertNotIn('rows', listed[r['id']]['bridge'])
        check = self.client.post(f'/api/reports/{r["id"]}/claim', json={'text': '收入增长，说明股价要涨'})
        self.assertEqual(check.status_code, 200)
        body = check.json()
        self.assertIn('market', {l['id'] for l in body['leaps']})
        self.assertIn('不是大模型', body['notice'])
        self.assertEqual(self.client.post(f'/api/reports/{r["id"]}/claim', json={'text': ''}).status_code, 422)
        self.assertEqual(self.client.post('/api/reports/missing/claim', json={'text': '收入增长'}).status_code, 404)
        self.assertEqual(self.client.get(f'/api/reports/{r["id"]}/changes').json()['status'], 'none')
        full = self.client.get(f'/api/reports/{r["id"]}').json()
        self.assertIn('headline', full['narrative']['brief'])
        self.assertIsInstance(full['narrative']['questions'], list)
        answer = self.client.post(f'/api/reports/{r["id"]}/ask', json={'text': '钱怎么没到账'}).json()
        self.assertEqual(answer['mode'], 'rules')
        self.assertEqual(answer['intents'][0], 'cash')
        self.assertTrue(answer['blocks'][0]['lines'])
        self.assertEqual(self.client.post(f'/api/reports/{r["id"]}/ask', json={'text': ''}).status_code, 422)
        md = self.client.get(f'/api/reports/{r["id"]}/export?format=md').text
        self.assertIn('一页结论', md)
        status = self.client.get('/api/status').json()
        self.assertEqual(status['ask'], 'rules')
    def test_existing_report_gets_profile_on_read(self):
        from test_profile import COVER, CH8
        r = self.client.post('/api/reports/upload', files={'file': ('old.txt', (COVER + '\n' + CH8).encode())}).json()
        r.pop('profile')
        with closing(sqlite3.connect(Path(self.tmp.name) / 'reports.db')) as db:
            with db:
                db.execute('UPDATE reports SET body=? WHERE id=?', (json.dumps(r), r['id']))
        self.assertEqual(self.client.get(f'/api/reports/{r["id"]}').json()['profile']['code']['value'], '300308')

    def test_stored_report_without_diagnosis_is_upgraded_once(self):
        from test_diagnosis import KEY, INCOME, BALANCE
        r = self.client.post('/api/reports/upload', files={'file': ('legacy.txt', '\n'.join((KEY, INCOME, BALANCE)).encode())}).json()
        for key in ('diagnosis', 'automatic', 'profile'):
            r.pop(key)
        with closing(sqlite3.connect(Path(self.tmp.name) / 'reports.db')) as db:
            with db:
                db.execute('UPDATE reports SET body=? WHERE id=?', (json.dumps(r), r['id']))
        listed = self.client.get('/api/reports').json()[0]
        self.assertTrue(listed['has_diagnosis'])
        self.assertEqual(len(listed['diagnosis']['signals']), 6)
        with closing(sqlite3.connect(Path(self.tmp.name) / 'reports.db')) as db:
            stored = json.loads(db.execute('SELECT body FROM reports WHERE id=?', (r['id'],)).fetchone()[0])
        self.assertIn('diagnosis', stored)
        self.assertEqual(stored['metrics'], [])

    def test_stored_old_table_results_are_refreshed_without_replacing_original(self):
        from test_automatic import SH_HEADER, SH_ROWS

        raw = (SH_HEADER + SH_ROWS).encode()
        r = self.client.post('/api/reports/upload', files={'file': ('annual.txt', raw)}).json()
        path = f'/api/reports/{r["id"]}'
        r['automatic'] = {'version': 'annual-table-v1', 'items': [], 'extracted_count': 0}
        r['ai_analysis'] = {'key': 'prior', 'result': {}}
        with closing(sqlite3.connect(Path(self.tmp.name) / 'reports.db')) as db, db:
            db.execute('UPDATE reports SET body=? WHERE id=?', (json.dumps(r), r['id']))
        fresh = self.client.get(path).json()
        self.assertEqual(fresh['automatic']['extracted_count'], 3)
        self.assertEqual(fresh['id'], r['id'])
        with closing(sqlite3.connect(Path(self.tmp.name) / 'reports.db')) as db:
            body, source = db.execute('SELECT body, source FROM reports WHERE id=?', (r['id'],)).fetchone()
        self.assertEqual(json.loads(body)['ai_analysis'], r['ai_analysis'])
        self.assertEqual(source, raw)
        self.assertEqual(self.client.post(path + '/automatic').status_code, 200)
        self.assertEqual(self.client.get(path + '/source').content, raw)

    def test_delete_report_removes_body_source_and_preserves_other_reports(self):
        first = self.client.post('/api/reports/upload', files={'file': ('first.txt', b'first original')}).json()
        other = self.client.post('/api/reports/upload', files={'file': ('other.txt', b'other original')}).json()
        endpoint = f'/api/reports/{first["id"]}'
        self.assertEqual(self.client.delete(endpoint).status_code, 204)
        for suffix in ('', '/source', '/export?format=json'):
            self.assertEqual(self.client.get(endpoint + suffix).status_code, 404)
        self.assertEqual(self.client.delete(endpoint).status_code, 404)
        self.assertEqual(self.client.get(f'/api/reports/{other["id"]}/source').content, b'other original')
        self.assertEqual([r['id'] for r in self.client.get('/api/reports').json()], [other['id']])
        with closing(sqlite3.connect(Path(self.tmp.name) / 'reports.db')) as db:
            self.assertIsNone(db.execute('SELECT source FROM reports WHERE id=?', (first['id'],)).fetchone())

    def test_delete_report_rejects_cross_origin(self):
        report = self.demo()
        endpoint = f'/api/reports/{report["id"]}'
        self.assertEqual(self.client.delete(endpoint, headers={'Origin': 'https://untrusted.example'}).status_code, 403)
        self.assertEqual(self.client.get(endpoint).status_code, 200)

    def test_diagnosis_upload_rerun_and_exports(self):
        from test_diagnosis import KEY, INCOME, BALANCE
        text = '\n'.join((KEY, INCOME, BALANCE))
        r = self.client.post('/api/reports/upload', files={'file': ('diagnosis.txt', text.encode())}).json()
        self.assertIn('diagnosis', r)
        self.assertEqual(len(r['diagnosis']['cards']), 6)
        self.assertEqual(r['metrics'], [])
        endpoint = f'/api/reports/{r["id"]}'
        self.assertIn('经营诊断', self.client.get(endpoint + '/export?format=md').text)
        self.assertIn('研判结论', self.client.get(endpoint + '/export?format=md').text)
        self.assertIn('diagnosis', self.client.get(endpoint + '/export?format=json').json())
        from app.diagnosis import VERSION
        self.assertEqual(self.client.post(endpoint + '/automatic').json()['diagnosis']['version'], VERSION)

    def test_diagnosis_demo_is_explicitly_synthetic(self):
        r = self.client.post('/api/reports/diagnosis-demo').json()
        self.assertTrue(r['synthetic'])
        self.assertEqual(r['source_type'], 'synthetic')
        self.assertEqual(r['diagnosis']['attention_count'], 6)
        self.assertIn('合成', r['description'])

    def test_upload_outputs_automatic_result_and_export_without_inputs(self):
        from test_automatic import TEXT
        response = self.client.post('/api/reports/upload', files={'file': ('auto.txt', TEXT.encode(), 'text/plain')})
        self.assertEqual(response.status_code, 200)
        report = response.json()
        self.assertEqual(report['automatic']['decided_count'], 3)
        self.assertEqual(report['metrics'], [])
        self.assertEqual(report['claims'], [])
        endpoint = f'/api/reports/{report["id"]}'
        self.assertIn('自动初筛', self.client.get(endpoint + '/export?format=md').text)
        self.assertIn('12000.00', self.client.get(endpoint + '/export?format=md').text)
        self.assertEqual(self.client.get(endpoint + '/export?format=json').json()['automatic']['decided_count'], 3)
        csv = self.client.get(endpoint + '/export?format=csv')
        self.assertEqual(csv.status_code, 200)
        self.assertIn('12000.00', csv.text)
        self.assertIn('未经人工确认', csv.text)

    def test_existing_upload_can_be_analyzed_without_manual_inputs(self):
        from test_automatic import TEXT
        report = self.client.post('/api/reports/upload', files={'file': ('old.txt', TEXT.encode())}).json()
        endpoint = f'/api/reports/{report["id"]}'
        report.pop('automatic')
        with closing(sqlite3.connect(Path(self.tmp.name) / 'reports.db')) as db:
            with db:
                db.execute('UPDATE reports SET body=? WHERE id=?', (json.dumps(report), report['id']))
        result = self.client.post(endpoint + '/automatic')
        self.assertEqual(result.status_code, 200)
        self.assertEqual(result.json()['automatic']['decided_count'], 3)
        self.assertEqual(result.json()['metrics'], [])

    def test_ledger_export_and_coverage(self):
        report = self.demo()
        self.assertEqual(len(report['ledger']), 11)
        fact = report['ledger'][0]
        self.assertEqual(fact['normalized_cny'], '1286400000')
        self.assertTrue(fact['quote_matched'])
        self.assertEqual(fact['source_location']['kind'], 'synthetic')
        self.assertNotIn('printed_page', fact['source_location'])
        self.assertFalse(report['coverage']['whole_document_checked'])
        endpoint = f'/api/reports/{report["id"]}'
        self.client.post(endpoint + '/analyze')
        exported = self.client.get(endpoint + '/export?format=json').json()
        self.assertEqual(exported['coverage']['checked_claims'], 3)
        self.assertEqual(exported['ledger'], self.client.get(endpoint).json()['ledger'])
        md = self.client.get(endpoint + '/export?format=md').text
        for text in ('事实账本', '1286400000', 'metric:revenue:current', 'ledger-v1', '不代表整份年报已检查'):
            self.assertIn(text, md)

    def test_incomplete_excerpt_can_be_saved_but_cannot_be_decided(self):
        report = self.demo()
        report['metrics'][0]['current_quote'] = '杜撰的摘录128640'
        endpoint = f'/api/reports/{report["id"]}'
        response = self.client.put(endpoint + '/inputs', json={'metrics': report['metrics'], 'claims': report['claims']})
        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.json()['ledger'][0]['ready'])
        result = self.client.post(endpoint + '/analyze').json()
        self.assertIsNone(result['findings'][0]['actual'])
        self.assertEqual(result['coverage']['decided_claims'], 2)

    def test_legacy_report_is_ready_in_library_too(self):
        report = self.demo()
        report.update(findings=[{'status': 'mismatch'}], status='analyzed')
        with closing(sqlite3.connect(Path(self.tmp.name) / 'reports.db')) as db:
            with db:
                db.execute('UPDATE reports SET body=? WHERE id=?', (json.dumps(report), report['id']))
        listing = self.client.get('/api/reports').json()[0]
        self.assertEqual(listing['status'], 'ready')
        self.assertNotIn('ledger', listing)

    def test_analysis_export_and_persistence(self):
        report = self.demo()
        rid = report["id"]
        result = self.client.post(f"/api/reports/{rid}/analyze").json()
        self.assertEqual([x["status"] for x in result["findings"]], ["mismatch", "mismatch", "consistent"])
        self.assertEqual(self.client.get(f"/api/reports/{rid}").json()["status"], "analyzed")
        exported = self.client.get(f"/api/reports/{rid}/export?format=md")
        self.assertIn("22.51", exported.text)
        self.assertIn("合成", exported.text)
        self.assertEqual(self.client.get(f"/api/reports/{rid}/export?format=json").json()["id"], rid)
        self.assertEqual(self.client.get("/api/reports").status_code, 200)

    def test_edit_invalidates_old_results_and_rechecks(self):
        report = self.demo()
        rid = report["id"]
        report["claims"][0]["stated"] = "22.51"
        result = self.client.put(f"/api/reports/{rid}/inputs", json={"metrics": report["metrics"], "claims": report["claims"]})
        self.assertEqual(result.status_code, 200)
        self.assertEqual(result.json()["findings"], [])
        self.assertEqual(self.client.post(f"/api/reports/{rid}/analyze").json()["findings"][0]["status"], "insufficient")

    def test_input_validation_and_unknown_report(self):
        report = self.demo()
        endpoint = f'/api/reports/{report["id"]}/inputs'
        self.assertEqual(self.client.put(endpoint, json={"metrics": [{"id": "bad"}], "claims": []}).status_code, 422)
        self.assertEqual(self.client.get("/api/reports/missing").status_code, 404)
        report["metrics"][0]["evidence_id"] = "does-not-exist"
        self.assertEqual(self.client.put(endpoint, json={"metrics": report["metrics"], "claims": report["claims"]}).status_code, 422)

    def test_text_upload_does_not_invent_metrics(self):
        response = self.client.post("/api/reports/upload", files={"file": ("report.txt", "营业收入：12000万元。".encode(), "text/plain")})
        self.assertEqual(response.status_code, 200)
        report = response.json()
        self.assertFalse(report["synthetic"])
        self.assertEqual(report["metrics"], [])
        self.assertIn("12000", report["evidence"][0]["text"])
        result = self.client.post(f'/api/reports/{report["id"]}/analyze')
        self.assertEqual(result.status_code, 200)
        self.assertEqual(result.json()['automatic']['status'], 'unsupported')

    def test_bad_pdf_and_scanned_pdf_rejected(self):
        response = self.client.post("/api/reports/upload", files={"file": ("bad.pdf", b"not-pdf", "application/pdf")})
        self.assertEqual(response.status_code, 422)
        writer = PdfWriter()
        writer.add_blank_page(width=200, height=200)
        data = io.BytesIO()
        writer.write(data)
        response = self.client.post("/api/reports/upload", files={"file": ("scan.pdf", data.getvalue(), "application/pdf")})
        self.assertEqual(response.status_code, 422)
        self.assertIn("OCR", response.json()["detail"])

    def test_upload_type_and_limit(self):
        self.assertEqual(self.client.post("/api/reports/upload", files={"file": ("bad.exe", b"abc")}).status_code, 415)
        self.assertEqual(self.client.post("/api/reports/upload", files={"file": ("big.txt", b"a" * (12 * 1024 * 1024 + 1))}).status_code, 413)

    def test_duplicate_ids_are_rejected(self):
        report = self.demo()
        report["metrics"].append(report["metrics"][0])
        response = self.client.put(f'/api/reports/{report["id"]}/inputs', json={"metrics": report["metrics"], "claims": report["claims"]})
        self.assertEqual(response.status_code, 422)

    def test_real_pdf_text_and_source_roundtrip(self):
        writer = PdfWriter()
        page = writer.add_blank_page(width=400, height=400)
        font = DictionaryObject({NameObject("/Type"): NameObject("/Font"), NameObject("/Subtype"): NameObject("/Type1"), NameObject("/BaseFont"): NameObject("/Helvetica")})
        page[NameObject("/Resources")] = DictionaryObject({NameObject("/Font"): DictionaryObject({NameObject("/F1"): font})})
        stream = DecodedStreamObject()
        stream.set_data(b"BT /F1 12 Tf 20 300 Td (Synthetic test: revenue 12000, prior 10000, growth 50%.) Tj ET")
        page[NameObject("/Contents")] = writer._add_object(stream)
        data = io.BytesIO()
        writer.write(data)
        response = self.client.post("/api/reports/upload", files={"file": ("test.pdf", data.getvalue(), "application/pdf")})
        self.assertEqual(response.status_code, 200)
        report = response.json()
        self.assertIn("revenue 12000", report["evidence"][0]["text"])
        self.assertEqual(self.client.get(f'/api/reports/{report["id"]}/source').content, data.getvalue())
        endpoint = f'/api/reports/{report["id"]}/pages'
        preview = self.client.get(endpoint + '/1.png')
        self.assertEqual(preview.status_code, 200)
        self.assertTrue(preview.content.startswith(b'\x89PNG\r\n\x1a\n'))
        self.assertEqual(preview.headers['content-type'], 'image/png')
        self.assertEqual(self.client.get(endpoint + '/0.png').status_code, 422)
        self.assertEqual(self.client.get(endpoint + '/2.png').status_code, 404)
        self.assertEqual(self.client.get(f'/api/reports/{report["id"]}/source').content, data.getvalue())

    def test_page_preview_rejects_non_pdf_and_unknown_report(self):
        report = self.demo()
        self.assertEqual(self.client.get(f'/api/reports/{report["id"]}/pages/1.png').status_code, 415)
        text = self.client.post('/api/reports/upload', files={'file': ('file.txt', b'hello')}).json()
        self.assertEqual(self.client.get(f'/api/reports/{text["id"]}/pages/1.png').status_code, 415)
        self.assertEqual(self.client.get('/api/reports/missing/pages/1.png').status_code, 404)

    def test_local_cross_origin_writes_rejected(self):
        self.assertEqual(self.client.post("/api/reports/demo", headers={"Origin": "https://untrusted.example"}).status_code, 403)


if __name__ == "__main__":
    unittest.main()
