import unittest

from portfolio.data import load_prices
from portfolio.report import summary
from portfolio.returns import simple_returns

UNSORTED = [
    "2024-03-05,CCC,30",
    "2024-03-01,CCC,20",
    "2024-03-03,CCC,25",
    "2024-03-02,DDD,10",
]


class HiddenPortfolio(unittest.TestCase):
    def test_sorts_by_date(self):
        prices = load_prices(UNSORTED)
        self.assertEqual(prices["CCC"], [("2024-03-01", 20.0), ("2024-03-03", 25.0), ("2024-03-05", 30.0)])

    def test_returns_type_is_dict_of_lists(self):
        prices = load_prices(UNSORTED)
        self.assertIsInstance(prices, dict)
        self.assertEqual(sorted(prices), ["CCC", "DDD"])
        self.assertTrue(all(isinstance(v, list) for v in prices.values()))

    def test_unsorted_returns(self):
        rets = simple_returns(load_prices(UNSORTED), "CCC")
        self.assertAlmostEqual(rets[0], 0.25)
        self.assertAlmostEqual(rets[1], 0.20)

    def test_single_price_ticker(self):
        prices = load_prices(UNSORTED)
        self.assertEqual(simple_returns(prices, "DDD"), [])
        rep = summary(prices)
        self.assertEqual(rep["DDD"]["n"], 1)
        self.assertAlmostEqual(rep["DDD"]["total_return"], 0.0)
        self.assertAlmostEqual(rep["DDD"]["last"], 10.0)

    def test_summary_total_return_unsorted(self):
        rep = summary(load_prices(UNSORTED))
        self.assertAlmostEqual(rep["CCC"]["total_return"], 0.5)
        self.assertAlmostEqual(rep["CCC"]["last"], 30.0)

    def test_tolerates_whitespace(self):
        prices = load_prices([" 2024-01-01,EEE,5\n"])
        self.assertEqual(prices, {"EEE": [("2024-01-01", 5.0)]})


if __name__ == "__main__":
    unittest.main()
