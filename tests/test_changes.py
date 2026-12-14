import unittest

from app.changes import changes


def fact(fid, current, previous):
    return {'id': fid, 'label': fid, 'current': current, 'previous': previous, 'unit': '元', 'page': 9, 'evidence_id': 'p9'}


def report(rid, year, revenue, profit, statuses, code='300502'):
    return {'id': rid, 'name': f'{rid}.pdf',
            'profile': {'code': {'value': code}, 'year': {'value': str(year)}, 'short_name': {'value': '新易盛'}},
            'diagnosis': {'facts': [fact('revenue', *revenue), fact('profit', *profit)],
                          'indicators': [{'id': 'gross_margin', 'current': str(40 + year - 2024), 'previous': '39.00'}],
                          'cards': [{'id': k, 'title': k, 'status': v} for k, v in statuses.items()]}}


class ChangesTest(unittest.TestCase):
    def setUp(self):
        self.old = report('a', 2024, ('200', '100'), ('300', '100'), {'cash': 'attention', 'growth': 'observed', 'margin': 'insufficient'})
        self.new = report('b', 2025, ('300', '200'), ('390', '300'), {'cash': 'observed', 'growth': 'attention', 'margin': 'observed'})

    def test_signals_move_and_trend_direction(self):
        c = changes(self.new, [self.new, self.old])
        self.assertEqual(c['status'], 'ready')
        moves = {s['id']: s['move'] for s in c['signals']}
        self.assertEqual(moves, {'cash': 'resolved', 'growth': 'new', 'margin': 'unknown'})
        trend = {t['id']: t for t in c['trend']}
        self.assertEqual(trend['revenue']['growth'], '50.00')
        self.assertEqual(trend['revenue']['prior_growth'], '100.00')
        self.assertEqual(trend['revenue']['direction'], 'decelerating')

    def test_restatement_is_flagged_without_choosing(self):
        self.new['diagnosis']['facts'][0]['previous'] = '199'
        c = changes(self.new, [self.old])
        row = next(r for r in c['restatements'] if r['id'] == 'revenue')
        self.assertFalse(row['same'])
        self.assertEqual(row['diff'], '-1.00')
        self.assertEqual(c['restated_count'], 1)

    def test_no_pair_without_identity_or_with_duplicates(self):
        self.assertEqual(changes(self.new, [self.new])['status'], 'none')
        other = report('c', 2024, ('1', '1'), ('1', '1'), {}, code='300308')
        self.assertEqual(changes(self.new, [other])['status'], 'none')
        dup = dict(self.old, id='d')
        result = changes(self.new, [self.old, dup])
        self.assertEqual(result['status'], 'none')
        self.assertIn('多份', result['reason'])


if __name__ == '__main__':
    unittest.main()
