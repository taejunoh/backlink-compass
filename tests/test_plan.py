import unittest
from scripts.plan import plan


class PlanTests(unittest.TestCase):
    def make(self, budget='0.0828', **kw):
        return plan('www.My.example.', ['a.example','b.example','c.example'], 100,
                    '0.024', kw.get('rate', '0.000036'), budget)

    def test_all_pairs(self):
        p = self.make()
        self.assertEqual(p['ceiling_usd'], '0.082800')
        self.assertEqual(len(p['calls']), 3)
        pairs = set()
        for req in p['calls']:
            self.assertEqual(req['max_cost_usd'], 0.0276)
            q, = req['params']
            self.assertEqual(q['exclude_targets'], ['my.example'])
            pairs.add(tuple(q['targets'].values()))
        self.assertEqual(len(pairs), 3)

    def test_refuse_whole_batch(self):
        for b in ['0', '0.082799']:
            self.assertEqual(self.make(b)['calls'], [])
        self.assertFalse(self.make(rate='0.0000360001')['within_budget'])

    def test_inputs(self):
        for b in ['NaN', '-1', 'Infinity']:
            with self.assertRaises(ValueError):
                self.make(b)
        for d in ['www.a.example', 'store.a.example', 'http://d.example', '1.2.3.4', 'c.example/']:
            with self.assertRaises(ValueError):
                plan(d, ['a.example','b.example'], 20, 1, 2, 3)
