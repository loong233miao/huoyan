import unittest
from unittest.mock import patch

from app.industry_evidence import capacity, parse_capacity, peer_breadth


TABLE = '''<title>2026年三季度全国规模以上工业产能利用率为73.1%</title>
<table><tr><td>行业</td><td>三季度</td><td>前三季度</td></tr>
<tr><td>产能利用率（%）</td><td>比上年同期增减（百分点）</td></tr>
<tr><td>通用设备制造业</td><td>79.6</td><td>0.6</td><td>70</td><td>2</td></tr></table>'''


class IndustryEvidenceTest(unittest.TestCase):
    def test_only_single_quarter_matching_source(self):
        self.assertEqual(parse_capacity(TABLE, '2026Q3')['通用设备制造业'], (79.6, .6))
        for invalid in [TABLE.replace('三季度', '前三季度'), TABLE.replace('79.6', '290'),
                        TABLE + TABLE.replace('79.6', '73'), TABLE.replace('百分点', '万元')]:
            with self.assertRaises(ValueError):
                parse_capacity(invalid, '2026Q3')

    def test_no_future_or_invented_mapping(self):
        with patch('app.industry_evidence.capacity_table', return_value={'通用设备制造业': (79.6, .6)}) as source:
            self.assertEqual(capacity('2026Q3', '银行Ⅱ', '2026-10-25')['status'], 'unmapped')
            self.assertEqual(capacity('2026Q3', '通用设备', '2026-10-01')['status'], 'later')
            self.assertEqual(capacity('2027Q1', '通用设备', '2027-04-25')['status'], 'missing')
            source.assert_not_called()
            self.assertEqual(capacity('2026Q3', '通用设备', '2026-10-25')['delta'], .6)

    def test_peer_metrics_have_separate_denominators(self):
        def row(code, value):
            return dict(code=code, industry='通用设备', industrial=True, yoy=dict(revenue=value),
                        rates=dict(revenue=10, inventory=value))
        own = row('own', 100)
        peers = [own, row('a', 5), row('b', 12), row('c', -1), row('d', None), row('e', 60) | {'industry': '银行'}]
        self.assertEqual(peer_breadth(own, peers), dict(count=3, growing=2, inventory_count=3, inventory_gap=-5))
        self.assertIsNone(peer_breadth(own, peers[:3])['inventory_gap'])
