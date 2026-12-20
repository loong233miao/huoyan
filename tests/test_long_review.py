import unittest
from unittest.mock import patch

from app.annual_evidence import management_plans, settle_plans
from app.long_review import FIELDS, expectations, long_checks, performance, plan_history, statements
from app.market import MarketUnavailable


class LongReviewTests(unittest.TestCase):
    def test_repeated_target_preserves_evidence_and_strict_threshold(self):
        plans = management_plans(['公司2025年计划实现营业收入超过2.01万亿元。',
                                  '公司2025年力争实现营业收入超过20100亿元。'], 2024)
        self.assertEqual(len(plans), 1)
        self.assertEqual(plans[0]['other_pages'], [2])
        self.assertEqual(plans[0]['target'], 2010000000000)
        prior = dict(plans=plans, date='2025-03-23', year=2024)
        actual = dict(year=2025, date='2026-03-25', url='pdf', sales=dict(page=11, value=2010000000000))
        settle_plans(prior, actual)
        self.assertFalse(plans[0]['met'])
        conflicting = management_plans(['公司2025年计划实现营业收入超过100亿元。公司2025年计划实现营业收入不低于100亿元。'], 2024)
        self.assertEqual(len(conflicting), 2)
        settle_plans(prior | dict(plans=conflicting), actual)
        self.assertTrue(all('met' not in plan for plan in conflicting))

    def test_plans_never_cross_a_gap_or_duplicate_version(self):
        anchor = dict(date='2026-04-30',name='示例',board='sh')
        reports = [dict(year=year,date=f'{year+1}-04-20',title='年度报告',url='pdf',id=str(year),disclosed_code='600001')
                   for year in (2025,2024,2022)]
        def read(url,document,limit):
            year = int(document)
            return [f'公司代码：600001 {year}年度报告', f'公司{year+1}年计划实现营业收入100亿元。',
                    f'单位：万元 {year}年 {year-1}年\n营业收入 900000 700000'],3
        with patch('app.long_review.public_pages',side_effect=read):
            records = plan_history(anchor,reports,2025)
            self.assertFalse(records[1]['plans'][0]['met'])
            self.assertNotIn('actual',records[3]['plans'][0])
            self.assertIn('issue',plan_history(anchor,reports+[reports[1]],2025)[1])

    def test_require_identity_date_and_balance(self):
        anchor = dict(code='000001', org='org', date='2026-04-10', kind='annual', year=2025)
        rows = {}
        for table, fields in FIELDS.items():
            rows['RPT_F10_FINANCE_' + table] = [dict(ORG_CODE='org', REPORT_DATE='2025-12-31',
                NOTICE_DATE='2026-04-10', UPDATE_DATE='2026-04-15', **{key: 10 for key in fields.values()})]
        balance = rows['RPT_F10_FINANCE_GBALANCE'][0]
        balance['TOTAL_ASSETS'] = 20
        def read():
            with patch('app.long_review.query_rows', side_effect=lambda table,*args: rows[table]):
                return statements(anchor,2025,2025,'2026-05-01')[0][0]
        self.assertTrue(read()['revised'])
        for field, value in [('ORG_CODE','other'),('NOTICE_DATE','2026-04-11'),('TOTAL_ASSETS',50)]:
            with patch.dict(balance, {field:value}):
                self.assertIn('reason',read())
        rows['RPT_F10_FINANCE_GBALANCE'].append(balance)
        self.assertIn('reason',read())

    def test_gaps_and_risk_combinations(self):
        base = dict(year=2023, cash=10, capex=3, net=6, retained=10, reserve=1, core=5, revenue=100,
                    assets=200, funds=30, short=30, interest=.2, receivables=20, collected=110, fixed=20, cip=1)
        rows = [base, base | dict(year=2024,cip=2), base | dict(year=2025,core=9,retained=20,cip=3,receivables=28,collected=100)]
        self.assertNotIn('incremental', performance(rows))
        self.assertEqual(performance(rows)['excluding_best'],14)
        self.assertEqual({item['group'] for item in long_checks(rows)}, {'资金','周转','收现','扩产'})
        revised = [rows[0], rows[1] | dict(revised=True), rows[2]]
        self.assertEqual(performance(revised), {'count': 1})
        self.assertEqual(long_checks(revised), [])
        revised_middle_year = [rows[0], rows[1] | dict(revised=True), rows[2] | dict(year=2025, cip=4),
                               rows[2] | dict(year=2026, cip=5)]
        self.assertFalse(any(item['group'] == '扩产' for item in long_checks(revised_middle_year)))
        rows[1] = dict(year=2024,reason='missing')
        self.assertEqual(performance(rows),{'count':1})
        self.assertEqual(long_checks(rows),[])

    def test_forecast_does_not_substitute_actual(self):
        entry = dict(SECURITY_NAME_ABBR='样本',YEAR1=2025,YEAR_MARK1='A',EPS1=2,YEAR2=2026,YEAR_MARK2='E',EPS2=1.5)
        with patch('app.long_review.query_rows',return_value=[entry]):
            anchor = dict(code='000001',name='样本')
            self.assertEqual(expectations(anchor,'2026-04-30')['estimates'],[dict(year=2026,eps=1.5)])
            with self.assertRaises(MarketUnavailable):
                expectations(anchor | dict(name='其他'),'2026-04-30')
