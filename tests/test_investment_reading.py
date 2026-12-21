import json
import unittest
from datetime import date
from unittest.mock import Mock
from unittest.mock import patch

from app.analyst import AnalystService
from app.interim_ai import run_interim_model
from test_filing_verification import parsed
from test_narrative import report
from test_periodic import Q1
from app.periodic import assess


class InvestmentReadingTest(unittest.TestCase):
    def test_model_gets_current_evidence_and_disproof_not_saved_notes(self):
        from test_cycle_reading import annual
        from app.investment_context import decision_context

        current = annual()
        current['cycle_reading'] = {'watch': '历史笔记不得作为模型事实'}
        case = decision_context(None, None, current)['operating_cycle']
        self.assertIn('库存涨得更快', case['hypothesis'])
        self.assertIn('现金', case['falsifier'])
        self.assertIn('8 件', str(case['checks']))
        self.assertNotIn('历史笔记', str(case))
        other = decision_context(None, None, annual(stock=('8', '10', '-20')))['operating_cycle']
        self.assertNotEqual(case['hypothesis'], other['hypothesis'])
        self.assertNotEqual(case['falsifier'], other['falsifier'])
        self.assertIsNone(decision_context(None, None, dict(current, synthetic=True))['operating_cycle'])

    def test_recent_announcements_are_bounded_company_matched_and_sourced(self):
        from app.investment_context import recent_disclosures

        market = Mock()
        market.company.return_value = {'code': '300502', 'orgId': 'org1'}

        def announcement(num, title, **extra):
            return {'orgId': 'org1', 'secCode': '300502', 'announcementTitle': title,
                    'adjunctUrl': f'finalpage/2026-11-19/{num}.PDF'} | extra

        market.query.return_value = ([announcement(10, '关于签订重大合同的公告'),
                                      announcement(11, '董事会决议公告'),
                                      announcement(12, '对外担保公告', orgId='other'),
                                      announcement(13, '终止上市公告', adjunctUrl='https://other.invalid/file.pdf')], False)
        with patch('app.investment_context.announcement_excerpt', return_value='合同尚未履行，交付和回款仍有不确定性。') as read:
            out = recent_disclosures(report() | {'source_type': 'pdf'}, market, date(2026, 11, 22))
        read.assert_called_once()
        self.assertEqual(out['status'], 'partial')
        self.assertEqual([d['title'] for d in out['sources']], ['关于签订重大合同的公告'])
        self.assertTrue(out['sources'][0]['url'].startswith('https://static.cninfo.com.cn/'))
        self.assertIn('合同尚未履行', out['sources'][0]['excerpt'])
        self.assertEqual(market.query.call_args.kwargs['max_pages'], 1)

    def test_question_search_uses_company_not_question_and_omits_current_pdf(self):
        from app.investment_context import recent_disclosures
        market = Mock()
        market.company.return_value = {'code': '300502', 'orgId': 'org1'}
        rows = [{'orgId': 'org1', 'secCode': '300502', 'announcementTitle': title,
                 'adjunctUrl': f'finalpage/2026-11-19/{num}.PDF'} for num, title in enumerate(['三季度报告', '业绩预告', '回购股份'])]
        market.query.return_value = rows, True
        current = report() | {'source_type': 'pdf', 'disclosure': {'code': '300502', 'url': 'https://static.cninfo.com.cn/finalpage/2026-11-19/0.PDF'}}
        with patch('app.investment_context.announcement_excerpt', return_value=(2, '公司披露业绩情况')):
            result = recent_disclosures(current, market, date(2026, 11, 22), question='我的私人问题：利润能持续增长吗')
        self.assertNotIn('我的私人问题', str(market.mock_calls))
        self.assertEqual([item['title'] for item in result['sources']], ['业绩预告', '回购股份'])
        self.assertEqual(result['sources'][0]['page'], 2)

    def test_no_later_filing_request_without_material_signal(self):
        from app.investment_context import later_focus

        calm = {'diagnosis': {'facts': [{'id': 'revenue', 'current': '106', 'previous': '100'},
                                        {'id': 'profit', 'current': '105', 'previous': '100'},
                                        {'id': 'cashflow', 'current': '103', 'previous': '100'}]}}
        self.assertFalse(later_focus(calm))
        self.assertIn('cashflow', later_focus(report()))

    def test_annual_and_interim_use_context_and_filter_unsupported_recommendations(self):
        source = {'id': 'a1', 'title': '关于签订重大合同的公告', 'date': '2026-11-19',
                  'url': 'https://static.cninfo.com.cn/finalpage/2026-11-19/10.PDF'}
        context = {'as_of': '2026-11-22', 'status': 'checked', 'sources': [source]}
        call = {'conclusion': '先区分订单增长与实际回款。',
                'reason': '合同公告可补充订单背景，但不能证明已经收到货款。',
                'suggestion': '在回款同步改善前，对增长持续性保持谨慎。',
                'basis': 'company', 'topic': 'growth', 'source_ids': ['a1']}
        for kind in ('annual', 'interim'):
            with self.subTest(kind=kind):
                llm = Mock(enabled=True, model='test-model', cache_id='')
                llm.chat.return_value = json.dumps({'topics': [], 'findings': [], 'judgments': [call,
                    call | {'topic': 'cash', 'suggestion': '建议买入，目标价777元。'},
                    call | {'topic': 'margin', 'source_ids': ['fabricated-source']}]}, ensure_ascii=False)
                if kind == 'annual':
                    result, key = AnalystService().run(report(), llm, market_context=context)
                else:
                    current = parsed('第一季度报告', Q1)
                    current['interim_view'] = assess(current, [])
                    result, key = run_interim_model(current, llm, 10, market_context=context)
                self.assertTrue(key)
                pack = json.loads(llm.chat.call_args.args[1])
                self.assertEqual(pack['decision_context']['announcements'][0]['id'], 'a1')
                self.assertIn('operating_cycle', pack['decision_context'])
                if kind == 'interim':
                    self.assertIn('一季度', pack['decision_context']['operating_cycle']['scope'])
                self.assertIn('替代解释', llm.chat.call_args.args[0])
                self.assertIn('经验', llm.chat.call_args.args[0])
                self.assertIn('现在该如何看待这家公司', llm.chat.call_args.args[0])
                self.assertIn('不要把跟踪计划当作建议', llm.chat.call_args.args[0])
                self.assertEqual(len(result['judgments']), 1)
                self.assertEqual(result['judgments'][0]['sources'], [source])
                self.assertNotIn('777', str(result))
