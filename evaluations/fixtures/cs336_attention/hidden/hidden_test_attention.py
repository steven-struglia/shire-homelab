import math
import unittest

from attention import causal_attention, softmax


def oracle(q, k, v):
    d = len(q[0])
    out = []
    for i in range(len(q)):
        s = [sum(a * b for a, b in zip(q[i], k[j])) / math.sqrt(d) for j in range(i + 1)]
        m = max(s)
        w = [math.exp(x - m) for x in s]
        z = sum(w)
        out.append([sum(w[j] / z * v[j][c] for j in range(i + 1)) for c in range(len(v[0]))])
    return out


Q = [[0.5, -1.0, 2.0], [1.5, 0.0, -0.5], [-1.0, 2.0, 0.5], [0.0, 1.0, 1.0]]
K = [[1.0, 0.5, -0.5], [-0.5, 1.0, 2.0], [2.0, -1.0, 0.0], [0.5, 0.5, 0.5]]
V = [[1.0, 2.0], [-1.0, 0.5], [3.0, -2.0], [0.0, 1.0]]


class HiddenAttention(unittest.TestCase):
    def assertVecsAlmostEqual(self, a, b):
        for ra, rb in zip(a, b):
            for x, y in zip(ra, rb):
                self.assertAlmostEqual(x, y, places=9)

    def test_softmax_negative_large(self):
        for got, want in zip(softmax([-1000.0, 0.0]), [0.0, 1.0]):
            self.assertAlmostEqual(got, want)

    def test_softmax_sums_to_one(self):
        self.assertAlmostEqual(sum(softmax([3.0, -2.0, 0.5, 10.0])), 1.0)

    def test_matches_oracle(self):
        self.assertVecsAlmostEqual(causal_attention(Q, K, V), oracle(Q, K, V))

    def test_rows_are_convex_combinations(self):
        ones = [[1.0, 1.0] for _ in range(4)]
        for row in causal_attention(Q, K, ones):
            for x in row:
                self.assertAlmostEqual(x, 1.0)

    def test_no_future_leakage(self):
        base = causal_attention(Q, K, V)
        k2 = [r[:] for r in K]
        v2 = [r[:] for r in V]
        k2[3] = [9.0, -9.0, 9.0]
        v2[3] = [100.0, -100.0]
        changed = causal_attention(Q, k2, v2)
        self.assertVecsAlmostEqual(base[:3], changed[:3])

    def test_large_scores_no_overflow(self):
        q = [[100.0] * 4, [100.0] * 4]
        out = causal_attention(q, q, [[1.0, 0.0], [0.0, 1.0]])
        for got, want in zip(out[1], [0.5, 0.5]):
            self.assertAlmostEqual(got, want)


if __name__ == "__main__":
    unittest.main()
