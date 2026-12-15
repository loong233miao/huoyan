import unittest

from scripts.method_index import classify, locate


class MethodIndexTest(unittest.TestCase):
    def test_local_reasoning_can_survive_market_commentary_but_not_promotion(self):
        text = '股票大盘板块涨停行情。' * 60 + '经营现金流的增长可能来自应付增加，因此还要比较回款与采购结算时间。'
        self.assertIn('结算与现金', locate(text))
        self.assertFalse(locate('扫码关注，应付增加导致经营现金流上升，不能当成回款。'))
        self.assertFalse(locate('应付账款、经营现金流。'))
        self.assertFalse(locate('营业收入和销售费用增长。' + '短线' * 160 + '所以毛利率下降。'))

    def test_untrusted_and_held_out_documents_do_not_supply_methods(self):
        row = dict(kind='answer', split='train', body='毛利率看起来高，但是销售费用上升比毛利额还快，说明利润未必能留下。', title='案例')
        self.assertIn('毛利与费用', classify(row, set())[1])
        for changes in [dict(split='eval'), dict(decision='重复'), dict(review=['可能转载'])]:
            self.assertFalse(classify(row | changes, set())[1])
        self.assertFalse(classify(row, {'案例'})[1])
        filing = dict(kind='reply', split='train', pages=[dict(page=1, text=row['body'])], redacted_pages=[1])
        self.assertFalse(classify(filing, set())[1])
        filing['redacted_pages'] = []
        self.assertEqual(classify(filing, set())[1]['毛利与费用'], '页1')
        filing['pages'][0]['text'] = '营业收入和毛利率下降，\n请结合销售费用率的变化，\n说明扣非利润下滑的合理性。'
        self.assertIn('毛利与费用', classify(filing, set())[1])
