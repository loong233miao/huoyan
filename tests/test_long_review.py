import unittest
from datetime import date
from tempfile import TemporaryDirectory
from pathlib import Path
from unittest.mock import patch

from app.annual_evidence import management_plans, settle_plans
from app.catalog import Catalog
from app.long_review import (FIELDS, asof_statement_rows, expectations, long_checks, performance, plan_history,
                             prepare_statement_history, statements, store_statement_history)
from app.market import Market, MarketUnavailable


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
                NOTICE_DATE='2026-04-09', UPDATE_DATE='2026-04-09', **{key: 10 for key in fields.values()})]
        balance = rows['RPT_F10_FINANCE_GBALANCE'][0]
        balance['TOTAL_ASSETS'] = 20
        def read():
            with patch('app.long_review.query_rows', side_effect=lambda table,*args: rows[table]):
                return statements(anchor,2025,2025,'2026-05-01')[0][0]
        self.assertFalse(read()['revised'])
        for field, value in [('ORG_CODE','other'),('NOTICE_DATE','2026-04-11'),('TOTAL_ASSETS',50)]:
            with patch.dict(balance, {field:value}):
                self.assertIn('reason',read())
        rows['RPT_F10_FINANCE_GBALANCE'].append(balance | {'TOTAL_ASSETS':30})
        self.assertIn('reason',read())

    def test_statement_snapshots_preserve_versions_and_select_asof_update(self):
        with TemporaryDirectory() as temp:
            catalog = Catalog(Path(temp) / 'catalog.db')
            prepare_statement_history(catalog)
            anchor = dict(code='000001',issuer='issuer',org='org',date='2025-04-20')
            fields = {'revenue':'TOTAL_OPERATE_INCOME'}
            base = dict(SECURITY_CODE='000001',ORG_CODE='org',REPORT_DATE='2024-12-31',NOTICE_DATE='2025-04-10',
                        UPDATE_DATE='2025-04-15',TOTAL_OPERATE_INCOME=100)
            store_statement_history(catalog,anchor,'GINCOME',fields,[base],'2025-04-20','2025-04-16T12:00:00+08:00')
            revised = base | {'UPDATE_DATE':'2025-05-10','TOTAL_OPERATE_INCOME':120}
            store_statement_history(catalog,anchor,'GINCOME',fields,[revised],'2025-12-01','2025-12-01T12:01:00+08:00')
            selected = asof_statement_rows(catalog,anchor,'GINCOME','2024-12-31')
            self.assertEqual(selected[0]['values']['revenue'],100)
            self.assertEqual(selected[0]['observed'],'2025-04-16T12:00:00+08:00')
            later_anchor = anchor | {'date':'2025-12-02'}
            self.assertEqual(asof_statement_rows(catalog,later_anchor,'GINCOME','2024-12-31')[0]['values']['revenue'],120)
            with catalog.connection() as db:
                self.assertEqual(db.execute('SELECT COUNT(*) FROM long_statement_snapshots').fetchone()[0],2)

    def test_same_source_update_date_with_conflicting_snapshots_is_blocked(self):
        with TemporaryDirectory() as temp:
            catalog = Catalog(Path(temp) / 'catalog.db')
            prepare_statement_history(catalog)
            anchor = dict(code='000001',issuer='issuer',org='org',date='2025-04-20')
            fields = {'revenue':'TOTAL_OPERATE_INCOME'}
            first = dict(SECURITY_CODE='000001',ORG_CODE='org',REPORT_DATE='2024-12-31',NOTICE_DATE='2025-04-10',
                         UPDATE_DATE='2025-04-15',TOTAL_OPERATE_INCOME=100)
            store_statement_history(catalog,anchor,'GINCOME',fields,[first],'2025-04-20','2025-04-16T12:00:00+08:00')
            store_statement_history(catalog,anchor,'GINCOME',fields,[first | {'TOTAL_OPERATE_INCOME':120}],
                                    '2025-04-20','2025-04-17T12:00:00+08:00')
            with patch('app.long_review.query_rows',return_value=[first]):
                rows,_ = statements(anchor,2024,2024,'2025-12-01',catalog)
            self.assertIn('reason',rows[0])
            self.assertIn('不同本机快照',rows[0]['reason'])

    def test_conflicting_rows_in_one_observation_are_never_archived(self):
        with TemporaryDirectory() as temp:
            catalog = Catalog(Path(temp) / 'catalog.db')
            prepare_statement_history(catalog)
            anchor = dict(code='000001',issuer='issuer',org='org',date='2025-04-20')
            fields = {'revenue':'TOTAL_OPERATE_INCOME'}
            first = dict(SECURITY_CODE='000001',ORG_CODE='org',REPORT_DATE='2024-12-31',NOTICE_DATE='2025-04-10',
                         UPDATE_DATE='2025-04-15',TOTAL_OPERATE_INCOME=100)
            second = first | {'TOTAL_OPERATE_INCOME':120}
            store_statement_history(catalog,anchor,'GINCOME',fields,[first,second],'2025-04-20','2025-04-16T12:00:00+08:00')
            self.assertEqual(asof_statement_rows(catalog,anchor,'GINCOME','2024-12-31'),[])

    def test_post_cutoff_observation_never_reconstructs_historical_values(self):
        with TemporaryDirectory() as temp:
            catalog = Catalog(Path(temp) / 'catalog.db')
            prepare_statement_history(catalog)
            anchor = dict(code='000001',issuer='issuer',org='org',date='2025-04-20')
            fields = {'revenue':'TOTAL_OPERATE_INCOME'}
            current = dict(SECURITY_CODE='000001',ORG_CODE='org',REPORT_DATE='2024-12-31',NOTICE_DATE='2025-04-10',
                           UPDATE_DATE='2025-04-15',TOTAL_OPERATE_INCOME=100)
            store_statement_history(catalog,anchor,'GINCOME',fields,[current],'2025-12-01','2025-12-01T12:00:00+08:00')
            self.assertEqual(asof_statement_rows(catalog,anchor,'GINCOME','2024-12-31'),[])

    def test_same_day_notice_or_observation_is_not_prior_knowledge(self):
        with TemporaryDirectory() as temp:
            catalog = Catalog(Path(temp) / 'catalog.db')
            prepare_statement_history(catalog)
            anchor = dict(code='000001',issuer='issuer',org='org',date='2025-04-20')
            current = dict(SECURITY_CODE='000001',ORG_CODE='org',REPORT_DATE='2024-12-31',NOTICE_DATE='2025-04-20',
                           UPDATE_DATE='2025-04-20',TOTAL_OPERATE_INCOME=100)
            store_statement_history(catalog,anchor,'GINCOME',{'revenue':'TOTAL_OPERATE_INCOME'},[current],
                                    '2025-04-20','2025-04-20T18:00:00+08:00')
            self.assertEqual(asof_statement_rows(catalog,anchor,'GINCOME','2024-12-31'),[])

    def test_same_day_notice_or_observation_is_not_prior_knowledge(self):
        with TemporaryDirectory() as temp:
            catalog = Catalog(Path(temp) / 'catalog.db')
            prepare_statement_history(catalog)
            anchor = dict(code='000001',issuer='issuer',org='org',date='2025-04-20')
            current = dict(SECURITY_CODE='000001',ORG_CODE='org',REPORT_DATE='2024-12-31',NOTICE_DATE='2025-04-20',
                           UPDATE_DATE='2025-04-20',TOTAL_OPERATE_INCOME=100)
            store_statement_history(catalog,anchor,'GINCOME',{'revenue':'TOTAL_OPERATE_INCOME'},[current],
                                    '2025-04-20','2025-04-20T18:00:00+08:00')
            self.assertEqual(asof_statement_rows(catalog,anchor,'GINCOME','2024-12-31'),[])

    def test_annual_original_page_reconciles_public_statement_values(self):
        with TemporaryDirectory() as temp:
            catalog = Catalog(Path(temp) / 'catalog.db')
            with catalog.connection() as db:
                db.execute('''INSERT INTO annual_versions VALUES (?,?,?,?,?,?,?,?,?,?)''',
                           ('issuer',2024,'000001','000001','示例股份','sh','2025-04-10','annual-1','2024年年度报告','pdf'))
            document = dict(issuer='issuer',year=2024,kind='annual',code='000001',disclosed_code='000001',name='示例股份',
                            board='sh',date='2025-04-10',document_id='annual-1',title='2024年年度报告',url='pdf')
            row = dict(year=2024,revenue=100000000,core=10000000,cash=20000000,profit=12000000)
            text = ('股票代码：000001 2024年度报告\n主要会计数据\n单位：万元 2024年 2023年\n营业收入 10000 9000\n'
                    '归属于上市公司股东的扣除非经常性损益的净利润 1000 800\n经营活动产生的现金流量净额 2000 1900')
            with patch('app.long_review.public_pages',return_value=([text],1)), \
                    patch('app.long_review.verified_year',return_value=True):
                from app.long_review import reconcile_annual_sources
                reconcile_annual_sources(catalog,dict(issuer='issuer',date='2026-04-10'),[row])
            self.assertEqual(row['source_status'],'收入、扣非和经营现金与年报同页复核一致；归母比较行未识别')
            self.assertEqual(row['source_audit']['page'],1)

    def test_annual_source_mismatch_blocks_year(self):
        with TemporaryDirectory() as temp:
            catalog = Catalog(Path(temp) / 'catalog.db')
            with catalog.connection() as db:
                db.execute('''INSERT INTO annual_versions VALUES (?,?,?,?,?,?,?,?,?,?)''',
                           ('issuer',2024,'000001','000001','示例股份','sh','2025-04-10','annual-1','2024年年度报告','pdf'))
            row = dict(year=2024,revenue=101000000,core=10000000,cash=20000000,profit=12000000)
            text = ('股票代码：000001 2024年度报告\n主要会计数据\n单位：万元 2024年 2023年\n营业收入 10000 9000\n'
                    '归属于上市公司股东的扣除非经常性损益的净利润 1000 800\n经营活动产生的现金流量净额 2000 1900')
            with patch('app.long_review.public_pages',return_value=([text],1)), \
                    patch('app.long_review.verified_year',return_value=True):
                from app.long_review import reconcile_annual_sources
                reconcile_annual_sources(catalog,dict(issuer='issuer',date='2026-04-10'),[row])
            self.assertIn('reason',row)
            self.assertIn('revenue',row['source_audit']['differences'])

    def test_original_annual_can_supply_single_year_without_fabricating_history(self):
        with TemporaryDirectory() as temp:
            catalog = Catalog(Path(temp) / 'catalog.db')
            with catalog.connection() as db:
                db.execute('''INSERT INTO annual_versions VALUES (?,?,?,?,?,?,?,?,?,?)''',
                           ('issuer',2024,'000001','000001','示例股份','sh','2025-04-10','annual-1','2024年年度报告','pdf'))
            row = dict(year=2024,reason='报告时点前无本机留存版本')
            text = ('股票代码：000001 2024年度报告\n主要会计数据\n单位：万元 2024年 2023年\n营业收入 10000 9000\n'
                    '归属于上市公司股东的扣除非经常性损益的净利润 1000 800\n经营活动产生的现金流量净额 2000 1900')
            with patch('app.long_review.public_pages',return_value=([text],1)), \
                    patch('app.long_review.verified_year',return_value=True):
                from app.long_review import reconcile_annual_sources
                reconcile_annual_sources(catalog,dict(issuer='issuer',date='2026-04-10'),[row])
            self.assertTrue(row['source_only'])
            self.assertNotIn('reason',row)
            self.assertEqual(performance([row]),{'count':0})
            self.assertEqual(long_checks([row]),[])

    def test_original_audit_does_not_hide_missing_balance_snapshots(self):
        with TemporaryDirectory() as temp:
            catalog = Catalog(Path(temp) / 'catalog.db')
            with catalog.connection() as db:
                db.execute('''INSERT INTO annual_versions VALUES (?,?,?,?,?,?,?,?,?,?)''',
                           ('issuer',2024,'000001','000001','示例股份','sh','2025-04-10','annual-1','2024年年度报告','pdf'))
            row = dict(year=2024,revenue=100000000,core=10000000,cash=20000000,
                       reason='GBALANCE 报告时点前无本机留存版本')
            text = ('股票代码：000001 2024年度报告\n主要会计数据\n单位：万元 2024年 2023年\n营业收入 10000 9000\n'
                    '归属于上市公司股东的扣除非经常性损益的净利润 1000 800\n经营活动产生的现金流量净额 2000 1900')
            with patch('app.long_review.public_pages',return_value=([text],1)), \
                    patch('app.long_review.verified_year',return_value=True):
                from app.long_review import reconcile_annual_sources
                reconcile_annual_sources(catalog,dict(issuer='issuer',date='2026-04-10'),[row])
            self.assertEqual(row['source_status'],'原件关键金额一致；GBALANCE 报告时点前无本机留存版本')
            self.assertIn('reason',row)

    def test_event_search_splits_large_period_until_all_pages_fit(self):
        class MarketStub:
            def __init__(self):
                self.calls=[]

            def query(self,stock,start,end,*,category,max_pages):
                self.calls.append((start,end,category,max_pages))
                if (date.fromisoformat(end)-date.fromisoformat(start)).days > 184:
                    return [],False
                return [],True

        from app.long_review import capital_events
        market = MarketStub()
        result = capital_events(market,dict(code='000001',issuer='issuer',name='示例',date='2025-01-02'),2024)
        self.assertFalse(result[2])
        self.assertGreater(result[3]['queries'],2)
        self.assertTrue(result[3]['complete'])
        self.assertEqual({item[2] for item in market.calls},{'category_ndbg_szsh;',''})

    def test_event_search_reports_query_limit_and_single_day_overflow(self):
        class MarketStub:
            def query(self,stock,start,end,*,category,max_pages):
                return [], False

        from app.long_review import capital_events
        result = capital_events(MarketStub(),dict(code='000001',issuer='issuer',name='示例',date='2025-01-02'),2024)
        self.assertTrue(result[2])
        self.assertFalse(result[3]['complete'])
        self.assertLessEqual(result[3]['queries'],result[3]['limit'])
        self.assertGreater(result[3]['queries'],2)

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
