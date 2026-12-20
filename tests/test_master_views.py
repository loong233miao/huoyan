import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from fastapi.testclient import TestClient

from app.cycle_reading import cycle_reading
from app.investment_context import case_from_reading
from app.main import create_app
from app.periodic import CAPEX_LABEL
from test_financial_checks import comparison
from test_filing_review import concentration, example
from test_operating_lenses import add, cash_report
from test_periodic import H1, report as interim_report


def with_investment(strong=False, cash=None, spending='9'):
    report = comparison(strong)
    flow = next(row for row in report['diagnosis']['facts'] if row['id'] == 'cashflow')
    if cash is not None:
        flow['current'] = cash
    text = (f'合并现金流量表\n经营活动产生的现金流量净额 {flow["current"]} 11\n二、投资活动产生的现金流量：\n'
            f'{CAPEX_LABEL} {spending} 5')
    report['evidence'].append(dict(id='cash', page=3, text=text))
    return report


def by_name(report):
    return {view['name']: view for view in cycle_reading(report)['perspectives']}


class MasterViewsTest(unittest.TestCase):
    def test_rival_explanations_depend_on_sales_not_just_net_cash(self):
        strong = by_name(concentration(example(), '75.00'))
        weak = by_name(example(90))
        self.assertIn('消失了', strong['查理·芒格']['title'])
        self.assertIn('依然增长', weak['查理·芒格']['title'])
        self.assertIn('30.00%', strong['彼得·林奇']['challenge'])
        self.assertIn('75.00%', strong['段永平']['challenge'])
        self.assertIn('10.43%', strong['霍华德·马克斯']['challenge'])
        self.assertNotIn('75.00%', weak['段永平']['challenge'])
        self.assertIn(5, [source['page'] for source in strong['彼得·林奇']['sources']])
        self.assertIn(3, [source['page'] for source in strong['查理·芒格']['sources']])

    def test_owner_cash_and_defensive_loss_stress_are_distinct(self):
        report = add(cash_report(14), inventory=(15, 10), receivables=(35, 20))
        report['evidence'].append(dict(id='capex', page=4, text=(
            '合并现金流量表\n经营活动产生的现金流量净额 20 10\n二、投资活动产生的现金流量：\n'
            f'{CAPEX_LABEL} 9 5')))
        views = by_name(report)
        self.assertIn('-1.00 万元', views['巴菲特']['challenge'])
        self.assertIn('2.50 万元', views['本杰明·格雷厄姆']['challenge'])
        self.assertTrue(all(view['challenge'] for view in views.values()))
        self.assertEqual(len({view['challenge'] for view in views.values()}), 6)
        report['bridge']['checks'][0]['ok'] = False
        self.assertNotIn('应付', by_name(report)['巴菲特']['challenge'])

    def test_independent_lenses_and_distinct_conclusions(self):
        weak, strong = with_investment(), with_investment(True)
        views = by_name(weak)
        self.assertEqual(len(views), 6)
        self.assertIn('-5.00 万元', views['巴菲特']['detail'])
        self.assertIn('-5.80 万元', views['霍华德·马克斯']['detail'])
        self.assertIn('5.40 万元', by_name(strong)['霍华德·马克斯']['detail'])
        self.assertIn('60.00 个百分点', views['彼得·林奇']['detail'])
        self.assertIn('6.00 万元', views['查理·芒格']['detail'])
        self.assertIn('10.00 个百分点', views['段永平']['detail'])
        self.assertIn('6.67 元', views['本杰明·格雷厄姆']['detail'])
        self.assertNotEqual(views['彼得·林奇']['title'], by_name(strong)['彼得·林奇']['title'])
        self.assertTrue(all(view['sources'] and view['check'] for view in views.values()))
        self.assertEqual([source['page'] for source in views['巴菲特']['sources']], [1, 3])
        self.assertNotIn('巴菲特', str(case_from_reading(weak['id'], cycle_reading(weak))))

    def test_scenario_direction_and_disagreement(self):
        stressed = with_investment(True, cash='-4')
        view = by_name(stressed)['霍华德·马克斯']
        self.assertIn('净流出增加', view['detail'])
        self.assertIn('-13.80 万元', view['detail'])
        self.assertIn('不够付', cycle_reading(stressed)['contrast'])
        self.assertIn('扣非利润却没增加', cycle_reading(with_investment(cash='10'))['contrast'])
        self.assertIn('20%', cycle_reading(with_investment(True, cash='10'))['contrast'])
        self.assertNotIn('霍华德·马克斯', by_name(with_investment(cash='0')))

    def test_incomplete_or_incompatible_evidence(self):
        report = comparison()
        for row in report['diagnosis']['facts']:
            if row['id'] in ('inventory', 'deducted_profit', 'cost'):
                row['evidence_id'] = 'other-report'
        views = by_name(report)
        self.assertEqual(set(views), {'巴菲特', '彼得·林奇', '查理·芒格'})
        self.assertIn('未核实购建支出', views['巴菲特']['check'])
        self.assertNotIn('存货', views['彼得·林奇']['detail'])
        report['company_brief'] = {'industry': dict(value='银行业', page=1, evidence_id='table')}
        self.assertNotIn('perspectives', cycle_reading(report))
        report['synthetic'] = True
        self.assertIsNone(cycle_reading(report))

    def test_upload_reload_uses_current_filing_only(self):
        with TemporaryDirectory() as tmp, TestClient(create_app(Path(tmp) / 'reports.db', catalog_path=Path(tmp) / 'catalog.db')) as client:
            text = '\n'.join(page['text'] for page in interim_report('半年度报告', H1)['evidence'])
            report = client.post('/api/reports/upload', files={'file': ('半年报.txt', text.encode())}).json()
            reading = report['cycle_reading']
            self.assertIn('半年累计', reading['scope'])
            self.assertTrue(reading['perspectives'])
            for view in reading['perspectives']:
                self.assertTrue(all(ref['report_id'] == report['id'] for ref in view['sources']))
            self.assertEqual(reading, client.get('/api/reports/' + report['id']).json()['cycle_reading'])
