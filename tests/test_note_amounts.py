import unittest

from app.note_amounts import note_amounts


class NoteAmountTests(unittest.TestCase):
    def test_aging_and_scope(self):
        page = ('5、应收账款\n(1)按账龄披露\n单位：万元\n账龄 期末账面余额 期初账面余额\n'
                '1 年以内（含 1 年） 70 80\n1 年以内小计 70 80\n1 至 2 年 15 10\n2 至 3 年 10 5\n3 年以上 5 5\n合计 100 100')
        entry = note_amounts([page],None)[0]
        self.assertEqual(entry['current']['part'],300000)
        self.assertEqual(entry['delta'],10)
        self.assertIsNone(note_amounts([page+'\n注：合并范围发生变化。'],None)[0]['delta'])
        self.assertFalse(note_amounts([page.replace('100 100','100 101')],None))
        self.assertFalse(note_amounts([page.replace('应收账款','其他应收账款')],None))
        self.assertFalse(note_amounts([page,page],None))

    def test_reconciled_inventory_and_research(self):
        page = ('存货分类\n单位：元\n期末余额 期初余额\n账面余额 存货跌价准备 账面价值 账面余额 存货跌价准备 账面价值\n'
                '合计 120 12 108 100 20 80')
        self.assertEqual(note_amounts([page],108)[0]['delta'],-10)
        self.assertFalse(note_amounts([page],None))
        self.assertFalse(note_amounts([page],98))
        self.assertFalse(note_amounts([page.replace('20 80','20 81')],108))
        research = '单位：元\n本期费用化研发投入 75\n本期资本化研发投入 25\n研发投入合计 100'
        self.assertEqual(note_amounts([research],None)[0]['current']['rate'],25)
        self.assertFalse(note_amounts([research.replace(' 25','')],None))
