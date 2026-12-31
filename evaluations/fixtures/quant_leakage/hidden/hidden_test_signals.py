import unittest

from signals import rolling_zscore, walk_forward_splits

XS = [100.0, 101.5, 99.0, 102.0, 104.5, 103.0, 98.0, 97.5, 101.0, 105.0,
      106.5, 104.0, 103.5, 108.0, 110.0, 107.0, 109.5, 111.0, 108.5, 112.0]


class HiddenSignals(unittest.TestCase):
    def test_no_lookahead(self):
        base = rolling_zscore(XS, 5)
        for i in range(len(XS)):
            perturbed = XS[: i + 1] + [x * 3.0 + 50.0 for x in XS[i + 1 :]]
            self.assertEqual(rolling_zscore(perturbed, 5)[i], base[i], f"index {i} uses future data")

    def test_matches_definition(self):
        out = rolling_zscore(XS, 5)
        hist = XS[7:12]
        mu = sum(hist) / 5
        sd = (sum((x - mu) ** 2 for x in hist) / 5) ** 0.5
        self.assertAlmostEqual(out[12], (XS[12] - mu) / sd)

    def test_zero_std_is_none(self):
        out = rolling_zscore([5.0] * 6 + [7.0], 5)
        self.assertIsNone(out[5])
        self.assertIsNone(out[6])

    def test_partial_split_dropped(self):
        self.assertEqual(
            walk_forward_splits(9, 4, 2),
            [([0, 1, 2, 3], [4, 5]), ([2, 3, 4, 5], [6, 7])],
        )

    def test_too_short(self):
        self.assertEqual(walk_forward_splits(5, 4, 2), [])

    def test_properties(self):
        for n, tr, te in [(20, 5, 3), (17, 6, 1), (30, 10, 5), (12, 3, 3)]:
            splits = walk_forward_splits(n, tr, te)
            self.assertEqual(len(splits), (n - tr) // te)
            for train, test in splits:
                self.assertEqual(len(train), tr)
                self.assertEqual(len(test), te)
                self.assertFalse(set(train) & set(test))
                self.assertLess(max(train), min(test))
                self.assertLessEqual(max(test), n - 1)
            tests = [i for _, t in splits for i in t]
            self.assertEqual(tests, list(range(tr, tr + len(tests))))


if __name__ == "__main__":
    unittest.main()
