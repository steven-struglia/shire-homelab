import unittest

from stats import ewma


class HiddenEwma(unittest.TestCase):
    def test_half(self):
        out = ewma([2.0, 4.0, 8.0], 0.5)
        for got, want in zip(out, [2.0, 3.0, 5.5]):
            self.assertAlmostEqual(got, want)

    def test_single(self):
        self.assertEqual(ewma([7.0], 0.3), [7.0])

    def test_alpha_above_one(self):
        with self.assertRaises(ValueError):
            ewma([1.0], 1.5)


if __name__ == "__main__":
    unittest.main()
