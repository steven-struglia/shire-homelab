"""Single-head causal attention in pure Python (CS336-style exercise, no numpy)."""
import math


def softmax(xs):
    """Softmax of a list of floats. Must be numerically stable for large magnitudes."""
    m = max(xs)
    exps = [math.exp(x - m) for x in xs]
    total = sum(exps)
    return [e / total for e in exps]


def causal_attention(q, k, v):
    d = len(q[0])
    scale = math.sqrt(d)
    out = []
    for i in range(len(q)):
        scores = [sum(a * b for a, b in zip(q[i], k[j])) / scale for j in range(i + 1)]
        weights = softmax(scores)
        out.append([sum(weights[j] * v[j][c] for j in range(i + 1)) for c in range(len(v[0]))])
    return out
