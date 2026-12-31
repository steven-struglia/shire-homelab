import math
import unittest

from attention import causal_attention, softmax


class TestAttention(unittest.TestCase):
    def test_softmax_large_logits(self):
        for got, want in zip(softmax([1000.0, 1000.0]), [0.5, 0.5]):
            self.assertAlmostEqual(got, want)

    def test_first_position_sees_only_itself(self):
        q = [[1.0, 0.0], [0.0, 1.0]]
        k = [[1.0, 0.0], [0.0, 1.0]]
        v = [[3.0, 4.0], [5.0, 6.0]]
        out = causal_attention(q, k, v)
        for got, want in zip(out[0], [3.0, 4.0]):
            self.assertAlmostEqual(got, want)

    def test_known_values(self):
        q = [[1.0, 0.0, 0.0, 0.0], [2.0, 0.0, 0.0, 0.0]]
        k = [[1.0, 0.0, 0.0, 0.0], [0.0, 0.0, 0.0, 0.0]]
        v = [[1.0, 0.0], [0.0, 1.0]]
        out = causal_attention(q, k, v)
        # Row 1 scores: [2, 0] / sqrt(4) = [1, 0]
        e = math.e
        for got, want in zip(out[1], [e / (e + 1), 1 / (e + 1)]):
            self.assertAlmostEqual(got, want)


if __name__ == "__main__":
    unittest.main()
