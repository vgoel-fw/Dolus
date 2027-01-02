"""regression floors for the securities-fraud eval. calibration may be tuned on, so its floor only catches
breakage. holdout and blind_holdout floors sit just under the scores frozen in evals/results."""
import copy
import json
import unittest
from unittest.mock import patch
from evals import run as R


class EvalTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.out = R.run()

    def s(self, track, split):
        return self.out[track]['summary'][split]

    def test_issue_spotting(self):
        self.assertGreaterEqual(self.s('issue_spotting', 'calibration')['f1'], 0.90)
        self.assertGreaterEqual(self.s('issue_spotting', 'holdout')['f1'], 0.58)
        self.assertGreaterEqual(self.s('issue_spotting', 'blind_holdout')['f1'], 0.48)
        self.assertLessEqual(self.s('issue_spotting', 'blind_holdout')['false_alarm_rate'], 0.13)

    def test_defense_facts(self):
        self.assertGreaterEqual(self.s('defense', 'calibration')['f1'], 0.94)
        self.assertGreaterEqual(self.s('defense', 'blind_holdout')['f1'], 0.47)
        self.assertLessEqual(self.s('defense', 'blind_holdout')['false_alarm_rate'], 0.15)

    def test_authority(self):
        self.assertGreaterEqual(self.s('authority', 'holdout')['hit@10'], 0.83)
        self.assertGreaterEqual(self.s('authority', 'holdout')['mrr@10'], 0.53)

    def test_matters(self):
        self.assertGreaterEqual(self.s('matters', 'holdout')['criteria_passed'], 0.87)
        self.assertGreaterEqual(self.s('matters', 'blind_holdout')['criteria_passed'], 0.79)

    def test_every_quote_is_exact(self):
        for m in self.out['matters']['items'].values():
            self.assertTrue(all(c['pass'] for c in m['checks'] if c['kind'] == 'grounded'), m['case'])

    def test_stress_and_claims(self):
        for split in R.SPLITS:
            by = self.s('stress', split)['by_test']
            for t in ('denied', 'other case', 'timing', 'wrong seller'):
                if t in by:
                    a, b = by[t].split('/'); self.assertEqual(a, b, (split, t))
        self.assertEqual(self.out['claims']['summary']['passed'], '6/6')

    def test_splits_do_not_share_opinions(self):
        for name, key in (('signals.json', 'document_id'), ('matters.json', 'document_id'), ('defense.json', 'document_id'), ('authority.json', 'citing_id')):
            seen = {}
            for i in R.load(name):
                self.assertEqual(seen.setdefault(i[key], i['split']), i['split'], name)

    def test_tampered_item_is_refused(self):
        bad = copy.deepcopy(R.load('matters.json')); bad[0]['text'] += 'x'
        real = R.load
        with patch.object(R, 'load', lambda n: bad if n == 'matters.json' else real(n)), self.assertRaises(ValueError):
            R.verify()


if __name__ == '__main__':
    unittest.main()
