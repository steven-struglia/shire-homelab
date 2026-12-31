"""Single-head causal attention in pure Python (CS336-style exercise, no numpy)."""
import math


def softmax(xs):
    """Softmax of a list of floats. Must be numerically stable for large magnitudes."""
    exps = [math.exp(x) for x in xs]
    total = sum(exps)
    return [e / total for e in exps]


def causal_attention(q, k, v):
    """Causal scaled dot-product attention.

    q, k: lists of T query/key vectors of dimension d. v: list of T value vectors.
    Score for query i and key j is dot(q[i], k[j]) / sqrt(d).
    Query i may attend only to keys j <= i (itself included). Disallowed positions
    must be excluded before normalising, so each row's weights sum to 1.
    Returns a list of T output vectors: out[i] = sum_j weight[i][j] * v[j].
    """
    d = len(q[0])
    out = []
    for i in range(len(q)):
        scores = [sum(a * b for a, b in zip(q[i], k[j])) / d for j in range(len(k))]
        weights = softmax(scores)
        weights = [w if j < i else 0.0 for j, w in enumerate(weights)]
        out.append([sum(weights[j] * v[j][c] for j in range(len(v))) for c in range(len(v[0]))])
    return out
