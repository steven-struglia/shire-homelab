import unittest

from bpe import get_pair_counts, merge, train_bpe


class TestBpe(unittest.TestCase):
    def test_pair_counts(self):
        self.assertEqual(get_pair_counts([1, 2, 3, 1, 2]), {(1, 2): 2, (2, 3): 1, (3, 1): 1})

    def test_merge(self):
        self.assertEqual(merge([1, 2, 3, 1, 2], (1, 2), 4), [4, 3, 4])

    def test_train_one_merge(self):
        ids, merges = train_bpe("abab", 1)
        self.assertEqual(merges, [((97, 98), 256)])
        self.assertEqual(ids, [256, 256])


if __name__ == "__main__":
    unittest.main()
