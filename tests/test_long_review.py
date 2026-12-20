import unittest
from unittest.mock import patch

from app.long_review import FIELDS, expectations, long_checks, performance, statements
from app.market import MarketUnavailable


class LongReviewTests(unittest.TestCase):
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
        self.assertEqual(performance(rows)['incremental'], .4)
        self.assertEqual(performance(rows)['excluding_best'],14)
        self.assertEqual({item['group'] for item in long_checks(rows)}, {'资金','周转','收现','扩产'})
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
