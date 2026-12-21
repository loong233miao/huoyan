import unittest
from unittest.mock import patch

from app.business_evidence import DETAILS, comparisons, detailed_statements, forensic_tests
from app.industry_evidence import capacity_trend
from app.market import MarketUnavailable
from app.operations import event_timeline
from test_operations import notice


class BusinessEvidenceTest(unittest.TestCase):
    def test_match_economic_profile_and_industry_not_code(self):
        def sample(number, industry='农化制品', capex=10):
            return dict(code=str(number), name='样本', period='2026Q1', industrial=True, industry=industry,
                        ttm=dict(core=8, revenue=100, cash=10, capex=capex), yoy=dict(revenue=number))

        rows = [sample(number) for number in range(4)] + [sample(5, capex=25)]
        rows += [sample(number, '种植业') for number in range(6, 9)]
        data = comparisons(rows[0], rows)
        self.assertEqual((data['median'], data['total']), (2, 3))
        self.assertEqual(data['groups'][0]['sample']['code'], '7')
        self.assertFalse(comparisons(sample(12, '银行Ⅱ') | {'industrial': False}, rows)['near'])
        self.assertFalse(comparisons(rows[0], rows[:-1])['groups'])

    def test_no_interpolated_utilization(self):
        with patch('app.industry_evidence.capacity_table', return_value={'通用设备制造业': (80, -1)}):
            record = capacity_trend('2026Q1', '通用设备', '2026-04-30')
            self.assertEqual(record['history'][0]['period'], '2025Q2')
            self.assertIn('连续四季', record['phase'])
            self.assertIn('缺口', capacity_trend('2023Q1', '通用设备', '2023-04-30')['phase'])

    def test_timeline_excludes_unrelated_issuers_and_future_notices(self):
        rows = [notice('123', '关于东区新材料项目投产进展的公告'), notice('121', '关于东区新材料项目延期的公告'),
                notice('200', '重大合同公告', '2026-10-28'), dict(notice('125', '中标公告'), orgId='other')]
        events = event_timeline(rows, dict(code='600001', orgId='issuer'), '2025-01-01', '2026-10-26')
        self.assertEqual([item['label'] for item in events], ['变更或中止', '投产'])
        self.assertEqual([item['group'] for item in events], ['东区新材料项目'] * 2)

    def test_only_verified_details(self):
        doc = dict(code='600001', year=2025, kind='annual', date='2026-04-01', org='org', industry='设备', revenue=100, url='')
        item = dict(SECURITY_CODE='600001', ORG_CODE='org', REPORT_DATE='2025-12-31', NOTICE_DATE='2026-04-01',
                    INDUSTRY_NAME='设备', TOTAL_OPERATE_INCOME=100)
        with patch('app.business_evidence.payload') as fetch:
            fetch.return_value = dict(result=dict(count=1, data=[item]))
            self.assertEqual(detailed_statements([doc])[0]['revenue'], 100)
            for invalid in [dict(item, SECURITY_CODE='600002'), dict(item, TOTAL_OPERATE_INCOME=90),
                            dict(item, NOTICE_DATE='2026-03-20'), dict(item, OPERATE_COST=float('nan'))]:
                fetch.return_value = dict(result=dict(count=1, data=[invalid]))
                with self.assertRaises(MarketUnavailable):
                    detailed_statements([doc])

    def test_cash_stress_and_missing_not_zero(self):
        blank = {key: None for group in DETAILS.values() for key in group}
        old = blank | dict(revenue=100, cost=70, payable=20, collected=110)
        now = blank | dict(revenue=150, cost=140, payable=60, collected=120, cash=10)
        tests = forensic_tests(now, old)
        self.assertEqual([item['value'] for item in tests], [-45, 35, -10])
        self.assertTrue(all(item['warning'] for item in tests))
        self.assertFalse(forensic_tests(now, None))
