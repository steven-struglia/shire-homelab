import unittest

from bpe import get_pair_counts, merge, train_bpe


class HiddenBpe(unittest.TestCase):
    def test_overlapping_counts(self):
        self.assertEqual(get_pair_counts([5, 5, 5]), {(5, 5): 2})

    def test_empty_and_single(self):
        self.assertEqual(get_pair_counts([]), {})
        self.assertEqual(get_pair_counts([7]), {})

    def test_non_overlapping_merge(self):
        self.assertEqual(merge([5, 5, 5], (5, 5), 9), [9, 5])
        self.assertEqual(merge([5, 5, 5, 5], (5, 5), 9), [9, 9])

    def test_merge_does_not_mutate_input(self):
        ids = [1, 2, 1, 2]
        merge(ids, (1, 2), 3)
        self.assertEqual(ids, [1, 2, 1, 2])

    def test_tie_break_largest_pair(self):
        _, merges = train_bpe("ab cd", 1)
        self.assertEqual(merges, [((99, 100), 256)])

    def test_chained_merges(self):
        ids, merges = train_bpe("aaaa", 2)
        self.assertEqual(merges, [((97, 97), 256), ((256, 256), 257)])
        self.assertEqual(ids, [257])

    def test_early_stop(self):
        self.assertEqual(train_bpe("a", 3), ([97], []))

    def test_utf8_bytes(self):
        self.assertEqual(train_bpe("é", 0), ([195, 169], []))


if __name__ == "__main__":
    unittest.main()
