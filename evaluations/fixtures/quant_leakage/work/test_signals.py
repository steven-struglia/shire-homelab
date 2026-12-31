import math
import unittest

from signals import rolling_zscore, walk_forward_splits


class TestSignals(unittest.TestCase):
    def test_zscore_known_value(self):
        out = rolling_zscore([1.0, 2.0, 3.0, 4.0, 10.0], 4)
        self.assertEqual(out[:4], [None] * 4)
        self.assertAlmostEqual(out[4], (10.0 - 2.5) / math.sqrt(1.25))

    def test_walk_forward(self):
        self.assertEqual(
            walk_forward_splits(10, 4, 2),
            [
                ([0, 1, 2, 3], [4, 5]),
                ([2, 3, 4, 5], [6, 7]),
                ([4, 5, 6, 7], [8, 9]),
            ],
        )


if __name__ == "__main__":
    unittest.main()
