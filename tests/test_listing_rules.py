import unittest
from datetime import date, timedelta
from decimal import Decimal

from app.listing_rules import annual_evidence, assess_rules


def annual(**values):
    return {key: {'value': str(value), 'page': 7, 'url': 'https://static.cninfo.com.cn/finalpage/2026-04-25/123.PDF', 'label': key}
            for key, value in values.items()}


class ListingRulesTest(unittest.TestCase):
    def check(self, facts=None, quotes=None, **kw):
        data = assess_rules({'code': '002783', 'a_only': True}, 2025, facts or {}, quotes or [], **kw)
        return {x['id']: x for x in data['checks']}

    def test_financial_warning_and_retirement_are_not_interchangeable(self):
        facts = annual(total_profit=-1, profit=2, deducted=1, revenue=400000000, equity=-1, audit='保留意见')
        checks = self.check(facts)
        self.assertEqual(checks['loss_revenue']['status'], 'unknown')
        self.assertEqual(checks['net_assets']['status'], 'met')
        self.assertEqual(checks['audit']['status'], 'not_met')
        self.assertEqual(checks['financial_exit']['status'], 'unknown')
        facts.update(annual(adjusted_revenue=299999999))
        self.assertEqual(self.check(facts)['loss_revenue']['status'], 'met')
        facts.update(annual(adjusted_revenue=300000000))
        self.assertEqual(self.check(facts)['loss_revenue']['status'], 'not_met')

    def test_one_profitable_year_and_executed_dividends_break_st_conditions(self):
        facts = annual(profit=142417411, deducted=121831482, dividends=99915331, internal_audit='标准无保留意见')
        checks = self.check(facts)
        for key in ('three_losses', 'dividends', 'internal_st', 'internal_two_years'):
            self.assertEqual(checks[key]['status'], 'not_met', key)
        self.assertEqual(checks['bank_freeze']['status'], 'unknown')

    def test_trading_boundaries_and_a_b_share_exception(self):
        end = date(2026, 11, 18)
        quotes = [((end - timedelta(days=119-n)).isoformat(), Decimal('0.99'), 40000) for n in range(120)]
        checks = self.check(quotes=quotes)
        self.assertEqual(checks['price']['status'], 'met')
        self.assertEqual(checks['volume']['status'], 'met')
        self.assertEqual(checks['holders']['status'], 'unknown')
        quotes[-1] = (end.isoformat(), Decimal('1'), 240000)
        self.assertEqual(self.check(quotes=quotes)['price']['status'], 'not_met')
        self.assertEqual(self.check(quotes=quotes)['volume']['status'], 'not_met')
        dual = assess_rules({'code': '000026', 'a_only': False}, None, {}, quotes)
        self.assertEqual(next(c for c in dual['checks'] if c['id'] == 'price')['status'], 'unknown')

    def test_dividend_ratio_excludes_even_below_absolute_floor(self):
        facts = annual(profit=100_000_000, prior_1_profit=100_000_000, prior_2_profit=100_000_000, dividends=30_000_000)
        self.assertEqual(self.check(facts)['dividends']['status'], 'not_met')

    def test_normative_delisting_cannot_be_excluded_from_on_time_current_filing(self):
        facts = {kind: {'year': 2025, 'date': '2026-04-25', 'url': 'https://static.cninfo.com.cn/finalpage/2026-04-25/123.PDF'}
                 for kind in ('annual_timely', 'h1_timely')}
        checks = self.check(facts)
        self.assertEqual(checks['report_late']['status'], 'not_met')
        self.assertEqual(checks['report_late_exit']['status'], 'unknown')

    def test_plain_revenue_never_substitutes_for_adjusted_revenue(self):
        checks = self.check(annual(total_profit=-1, profit=-2, deducted=-3, revenue=1))
        self.assertEqual(checks['loss_revenue']['status'], 'unknown')

    def test_market_cap_requires_exact_unadjusted_window(self):
        quotes = [((date(2026, 11, 18) - timedelta(days=19-n)).isoformat(), Decimal('2'), 40000) for n in range(20)]
        caps = {day: Decimal('499999999') for day, _, _ in quotes}
        self.assertEqual(self.check(quotes=quotes, caps=caps)['market_cap']['status'], 'met')
        caps[quotes[-1][0]] = Decimal('500000000')
        self.assertEqual(self.check(quotes=quotes, caps=caps)['market_cap']['status'], 'not_met')
        caps.pop(quotes[-1][0])
        self.assertEqual(self.check(quotes=quotes, caps=caps)['market_cap']['status'], 'unknown')
        self.assertEqual(self.check(quotes=quotes, quote_stale=True, caps=caps)['market_cap']['status'], 'unknown')

    def test_extracts_tax_profit_and_comparatives_only_from_correct_scope(self):
        from app.diagnosis import statement_facts
        proof = {'page': 76, 'id': 'p76', 'text': '合并利润表\n单位：元\n项目 2025年度 2024年度\n四、利润总额（亏损总额以“－”号填列） 353,793,786.70 150,237,445.12\n五、净利润 2.00 1.00\n母公司利润表\n单位：元\n项目 2025年度 2024年度\n四、利润总额 10.00 9.00'}
        report = {'evidence': [proof, {'page': 7, 'id': 'p7', 'text': '主要会计数据和财务指标\n2025年 2024年 本年比上年增减 2023年\n归属于上市公司股东的净利润（元） 1.00 -2.00 4.00% 3.00\n归属于上市公司股东的扣除非经常性损益的净利润（元） -1.00 -4.00 1.00% 2.00'}]}
        items = statement_facts(report)
        self.assertEqual(items['profit_before_tax']['current'], '353793786.70')
        data = annual_evidence(report | {'diagnosis': {'facts': list(items.values())}},
                               {'year': 2025, 'url': 'https://static.cninfo.com.cn/finalpage/2026-04-25/123.PDF'})
        self.assertEqual(data['prior_2_deducted']['value'], '2.00')
        self.assertEqual(self.check(data)['three_losses']['status'], 'not_met')
