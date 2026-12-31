import unittest

from stats import ewma


class TestEwma(unittest.TestCase):
    def test_empty(self):
        self.assertEqual(ewma([], 0.5), [])

    def test_alpha_one_is_identity(self):
        self.assertEqual(ewma([1.0, 2.0, 3.0], 1.0), [1.0, 2.0, 3.0])

    def test_known_values(self):
        out = ewma([0.0, 10.0, 10.0], 0.2)
        for got, want in zip(out, [0.0, 2.0, 3.6]):
            self.assertAlmostEqual(got, want)

    def test_bad_alpha(self):
        with self.assertRaises(ValueError):
            ewma([1.0], 0.0)


if __name__ == "__main__":
    unittest.main()
