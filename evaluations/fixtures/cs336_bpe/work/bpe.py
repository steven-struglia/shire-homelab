"""Byte-level BPE training (simplified, in the style of Stanford CS336 assignment 1)."""


def get_pair_counts(ids):
    """Count every adjacent pair in a list of token ids.

    Overlapping occurrences all count: [5, 5, 5] contains the pair (5, 5) twice.
    Returns a dict mapping (a, b) -> count.
    """
    raise NotImplementedError


def merge(ids, pair, new_id):
    """Return a new list where occurrences of `pair` are replaced by `new_id`.

    Scan left to right; when a match is replaced, both of its tokens are consumed,
    so matches never overlap: merge([5, 5, 5], (5, 5), 9) == [9, 5].
    """
    raise NotImplementedError


def train_bpe(text, num_merges):
    """Train byte-level BPE on `text`.

    Start from the UTF-8 bytes of `text` (ids 0-255). Then repeat up to `num_merges` times:
      1. Count adjacent pairs in the current ids.
      2. Pick the most frequent pair. Break ties by choosing the lexicographically
         largest pair, comparing pairs as tuples of ints.
      3. Assign it the next new id: 256 for the first merge, then 257, and so on.
      4. Merge that pair everywhere in the ids.
    Stop early if there are no pairs left.

    Returns (ids, merges), where merges is the list of ((a, b), new_id) in order.
    """
    raise NotImplementedError
