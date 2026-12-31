import unittest

from portfolio.data import load_prices
from portfolio.report import summary
from portfolio.returns import simple_returns

ROWS = [
    "2024-01-02,AAA,100",
    "2024-01-02,BBB,50",
    "2024-01-03,AAA,110",
    "2024-01-03,BBB,55",
    "2024-01-04,AAA,99",
]


class TestPortfolio(unittest.TestCase):
    def test_load_prices_shape(self):
        prices = load_prices(ROWS)
        self.assertEqual(
            prices,
            {
                "AAA": [("2024-01-02", 100.0), ("2024-01-03", 110.0), ("2024-01-04", 99.0)],
                "BBB": [("2024-01-02", 50.0), ("2024-01-03", 55.0)],
            },
        )

    def test_simple_returns(self):
        rets = simple_returns(load_prices(ROWS), "AAA")
        self.assertEqual(len(rets), 2)
        self.assertAlmostEqual(rets[0], 0.10)
        self.assertAlmostEqual(rets[1], -0.10)

    def test_summary(self):
        rep = summary(load_prices(ROWS))
        self.assertEqual(rep["AAA"]["n"], 3)
        self.assertAlmostEqual(rep["AAA"]["last"], 99.0)
        self.assertAlmostEqual(rep["BBB"]["total_return"], 0.10)


if __name__ == "__main__":
    unittest.main()
