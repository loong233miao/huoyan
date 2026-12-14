import json
import time
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

from fastapi.testclient import TestClient

from app.catalog import Catalog
from app.main import Store, create_app, parse_upload
from app.llm import LLM
from test_catalog import annual
from test_periodic import Q1, H1, Q3, report


def parsed(title, table, code='002685'):
    text = '\n'.join(e['text'] for e in report(title, table, code=code)['evidence'])
    return parse_upload(text.encode(), 'fixture.txt')


class FilingVerificationTest(unittest.TestCase):
    def test_quarter_checks_official_next_period_and_calculates_qoq(self):
        from app.filing_verification import check_filing, select_filing

        current = parsed('第一季度报告', Q1)
        with TemporaryDirectory() as tmp:
            catalog = Catalog(Path(tmp) / 'catalog.db')
            catalog.save('h1', [annual(12, '2026年半年度报告', '2026-08-30', '002685', '华东重机')], {}, kind='h1')
            catalog.save('q3', [annual(13, '2026年三季度报告', '2026-10-30', '002685', '华东重机')], {}, kind='q3')
            row = select_filing(current, catalog)
            self.assertEqual(row['id'], '12')
            load = Mock(return_value=parsed('半年度报告', H1))
            result = check_filing(current, row, load)
            load.assert_called_once_with(row)
            self.assertEqual(result['status'], 'checked')
            revenue = result['facts'][0]
            self.assertEqual((revenue['current'], revenue['previous'], revenue['change'], revenue['comparison']), ('100.00', '110.00', '-9.09', '环比'))
            self.assertEqual(revenue['page'], 1)
            self.assertIn('官方', result['note'])
            load.return_value = parsed('半年度报告', H1, code='600519')
            self.assertEqual(check_filing(current, row, load)['status'], 'unverified')

    def test_annual_does_not_compare_full_year_to_a_single_quarter(self):
        from app.filing_verification import check_filing

        current = {'profile': {'code': {'value': '002685'}, 'year': {'value': '2025'}}, 'diagnosis': {}}
        row = {'code': '002685', 'disclosed_code': '002685', 'kind': 'q3', 'year': 2026, 'date': '2026-10-30',
               'id': '13', 'url': 'https://static.cninfo.com.cn/finalpage/2026-10-30/13.PDF'}
        data = check_filing(current, row, lambda _: parsed('第三季度报告', Q3))
        self.assertEqual(data['status'], 'checked')
        revenue = data['facts'][0]
        self.assertEqual((revenue['comparison'], revenue['change'], revenue['current']), ('同比', '-10.00', '80.00'))
        self.assertIn('不与原报告直接', data['note'])
        self.assertEqual(check_filing(current, None, Mock())['status'], 'not_found')

    def test_periodic_checks_raw_identity_and_recomputes_reported_comparison(self):
        from app.filing_verification import check_filing

        current = {'profile': {'code': {'value': '002685'}, 'year': {'value': '2025'}}}
        row = {'code': '002685', 'disclosed_code': '002685', 'kind': 'h1', 'year': 2026, 'date': '2026-08-30',
               'id': '12', 'url': 'https://static.cninfo.com.cn/finalpage/2026-08-30/12.PDF'}
        later = parsed('半年度报告', H1.replace('16.67%', '-50.00%', 1))
        result = check_filing(current, row, lambda _: later)
        self.assertEqual(result['facts'][0]['change'], '16.67')
        self.assertTrue(result['facts'][0]['rate_conflict'])
        later['profile']['code'] = {'value': '002685'}
        later['interim']['code'] = ''
        self.assertEqual(check_filing(current, row, lambda _: later)['status'], 'unverified')

    def test_annual_amounts_are_normalized_and_recomputed(self):
        from app.filing_verification import check_filing

        current = {'profile': {'code': {'value': '002685'}, 'year': {'value': '2024'}}}
        row = {'code': '002685', 'disclosed_code': '002685', 'kind': 'annual', 'year': 2025, 'date': '2026-04-22',
               'id': '15', 'url': 'https://static.cninfo.com.cn/finalpage/2026-04-22/15.PDF'}
        latest = {'profile': {'code': {'value': '002685'}, 'year': {'value': '2025'}}, 'diagnosis': {'facts': [
            {'id': 'revenue', 'unit': '万元', 'period': '2025年度', 'previous_period': '2024年度',
             'current': '80', 'previous': '100', 'page': 7},
        ]}}
        result = check_filing(current, row, lambda _: latest)
        self.assertEqual(result['status'], 'checked')
        fact, = result['facts']
        self.assertEqual((fact['current'], fact['previous'], fact['change'], fact['page']), ('800000.00', '1000000.00', '-20.00', 7))

    def test_three_quarters_automatically_uses_the_official_first_quarter(self):
        from app.filing_verification import check_filing, select_filing, select_companion

        current = parsed('半年度报告', H1)
        with TemporaryDirectory() as tmp:
            catalog = Catalog(Path(tmp) / 'catalog.db')
            catalog.save('q1', [annual(11, '2026年第一季度报告', '2026-04-30', '002685', '华东重机')], {}, kind='q1')
            catalog.save('q3', [annual(13, '2026年第三季度报告', '2026-10-30', '002685', '华东重机')], {}, kind='q3')
            row = select_filing(current, catalog)
            base = select_companion(current, row, catalog)
            load = Mock(side_effect=[parsed('第三季度报告', Q3), parsed('第一季度报告', Q1)])
            data = check_filing(current, row, load, companion=base)
            self.assertEqual(load.call_count, 2)
            f = data['facts'][0]
            self.assertEqual((f['current'], f['previous'], f['change'], f['comparison']), ('80.00', '100.00', '-20.00', '环比'))
            self.assertEqual(f['companion']['filing']['id'], '11')
            self.assertEqual(f['companion']['pages'], [1])
            self.assertEqual(f['baseline_pages'], [1])

            load = Mock(side_effect=[parsed('第三季度报告', Q3), OSError('private error')])
            data = check_filing(current, row, load, companion=base)
            self.assertEqual(data['facts'][0]['comparison'], '同比')
            self.assertTrue(data['companion_unavailable'])
            self.assertNotIn('private error', data['note'])

    def test_second_quarter_strips_questions_from_local_reading_notes(self):
        from app.periodic import reading_notes

        rows = [
            {'key': 'revenue', 'qoq': '-10.00', 'yoy': '-20.00'},
            {'key': 'profit', 'qoq': '1.00', 'delta': '1.00', 'current': '2', 'prior': '1'},
            {'key': 'cashflow', 'delta': '-2.00', 'current': '-2', 'prior': '1'},
        ]
        text = ' '.join(reading_notes(rows, [], [], False, 2))
        self.assertIn('不能据此判定业务持续收缩', text)
        self.assertIn('现有数字不能证实背离原因', text)
        self.assertNotRegex(text, r'值得继续跟踪|需要.*核查|下一期.*看')

    def test_annual_requires_matching_comparison_periods(self):
        from app.filing_verification import check_filing

        current = {'profile': {'code': {'value': '002685'}, 'year': {'value': '2024'}}}
        row = {'code': '002685', 'disclosed_code': '002685', 'kind': 'annual', 'year': 2025, 'date': '2026-04-22',
               'id': '15', 'url': 'https://static.cninfo.com.cn/finalpage/2026-04-22/15.PDF'}
        latest = {'profile': {'code': {'value': '002685'}, 'year': {'value': '2025'}}, 'diagnosis': {'facts': [
            {'id': 'revenue', 'unit': '万元', 'period': '2025年度', 'previous_period': '2023年度',
             'current': '80', 'previous': '100', 'page': 7},
        ]}}
        self.assertEqual(check_filing(current, row, lambda _: latest)['status'], 'no_comparison')

    def test_year_to_year_conclusion_requires_the_same_baseline(self):
        from app.filing_verification import check_filing

        def doc(year, current, previous):
            return {'profile': {'code': {'value': '002685'}, 'year': {'value': str(year)}}, 'diagnosis': {'facts': [
                {'id': 'revenue', 'unit': '万元', 'period': f'{year}年度', 'previous_period': f'{year-1}年度',
                 'current': current, 'previous': previous, 'page': 7},
            ]}}
        row = {'code': '002685', 'disclosed_code': '002685', 'kind': 'annual', 'year': 2025, 'date': '2026-04-22',
               'id': '15', 'url': 'https://static.cninfo.com.cn/finalpage/2026-04-22/15.PDF'}
        current = doc(2024, '100', '90')
        result = check_filing(current, row, lambda _: doc(2025, '80', '100'))
        self.assertEqual(result['continuity'][0]['conclusion'], '由同比上升转为同比下降')
        result = check_filing(current, row, lambda _: doc(2025, '80', '105'))
        self.assertEqual(result['continuity'], [])

    def test_interim_api_retains_real_facts_when_model_fails_and_caches_success(self):
        llm = LLM('https://example.invalid/v1', 'test-key', 'm')
        with TemporaryDirectory() as tmp, patch('app.main.LLM.from_env', return_value=llm):
            db, index = Path(tmp) / 'reports.db', Path(tmp) / 'catalog.db'
            catalog = Catalog(index)
            catalog.save('h1', [annual(12, '2026年半年度报告', '2026-08-30', '002685', '华东重机')], {}, kind='h1')
            current, later = parsed('第一季度报告', Q1), parsed('半年度报告', H1)
            Store(db).save(current)
            with TestClient(create_app(db, catalog_path=index)) as client, \
                    patch('app.main.download_annual', return_value=b'document') as download, \
                    patch('app.main.parse_upload', return_value=later), \
                    patch.object(llm, 'chat', side_effect=[OSError('private details'), '{"findings":[]}']) as chat:
                url = f"/api/reports/{current['id']}/interim-analysis"

                def run():
                    self.assertEqual(client.post(url, json={'consent': True}).status_code, 200)
                    for _ in range(100):
                        response = client.get(url)
                        self.assertEqual(response.status_code, 200)
                        if response.json()['job']['status'] != 'running':
                            return response.json()
                        time.sleep(.01)
                    self.fail('analysis worker did not finish')

                failed = run()
                self.assertIsNone(failed['result'])
                self.assertEqual(failed['job']['status'], 'failed')
                self.assertEqual(failed['job']['filing_verification']['facts'][0]['change'], '-9.09')
                self.assertNotIn('private details', json.dumps(failed))
                saved = run()
                self.assertEqual(saved['job']['status'], 'done')
                self.assertEqual(saved['result']['filing_verification']['facts'][0]['change'], '-9.09')
                self.assertFalse(saved['can_refresh'])
                self.assertEqual(client.post(url, json={'consent': True}).json()['result'], saved['result'])
                self.assertEqual((chat.call_count, download.call_count), (2, 2))
                self.assertEqual([r['id'] for r in client.get('/api/reports').json()], [current['id']])

    def test_annual_api_saves_separate_later_facts_and_does_not_auto_call_the_model(self):
        from test_narrative import report as narrative_report

        llm = LLM('https://example.invalid/v1', 'test-key', 'm')
        current = narrative_report() | {'period_parser': None}
        current['diagnosis']['facts'][0].update(period='2024年度', previous_period='2023年度')
        later = {'profile': {'code': {'value': '300502'}, 'year': {'value': '2025'}}, 'diagnosis': {'facts': [
            {'id': 'revenue', 'unit': '元', 'period': '2025年度', 'previous_period': '2024年度',
             'current': '200', 'previous': '279', 'page': 7},
        ]}}
        reply = json.dumps({'topics': [{'id': 'growth', 'analysis': '本期归母净利润增速高于收入。下一期看收入是否继续增长。'}]}, ensure_ascii=False)
        with TemporaryDirectory() as tmp, patch('app.main.LLM.from_env', return_value=llm):
            db, index = Path(tmp) / 'reports.db', Path(tmp) / 'catalog.db'
            Catalog(index).save('annual', [annual(15, '2025年年度报告', '2026-04-22', '300502', '新易盛')], {})
            Store(db).save(current)
            with TestClient(create_app(db, catalog_path=index)) as client, \
                    patch.object(Store, 'upgrade', autospec=True, side_effect=lambda _, r: r), \
                    patch('app.main.download_annual', return_value=b'document') as download, \
                    patch('app.main.parse_upload', return_value=later), \
                    patch.object(llm, 'chat', return_value=reply) as chat:
                url = '/api/reports/r/analysis'
                self.assertEqual(client.get(url).json()['analysis']['mode'], 'local')
                self.assertEqual(client.post(url, json={'consent': False}).status_code, 422)
                chat.assert_not_called()
                self.assertEqual(client.post(url, json={'consent': True}).status_code, 200)
                for _ in range(100):
                    saved = client.get(url).json()
                    if saved['job']['status'] != 'running':
                        break
                    time.sleep(.01)
                self.assertEqual(saved['job']['status'], 'done')
                analysis = saved['analysis']
                self.assertEqual(analysis['mode'], 'model')
                self.assertEqual(analysis['filing_verification']['facts'][0]['change'], '-28.32')
                self.assertEqual(analysis['filing_verification']['continuity'][0]['conclusion'], '由同比上升转为同比下降')
                self.assertNotIn('下一期看', json.dumps(analysis, ensure_ascii=False))
                self.assertEqual(client.post(url, json={'consent': True}).json()['analysis']['mode'], 'model')
                self.assertEqual((chat.call_count, download.call_count), (1, 1))
