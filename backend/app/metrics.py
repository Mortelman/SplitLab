"""Normal approximation for planning and Newcombe's interval for B minus A."""

from math import ceil, exp, hypot, lgamma, log, sqrt
from statistics import NormalDist

Z = NormalDist().inv_cdf(0.975)
POWER = NormalDist().inv_cdf(0.8)


def sample_size(p, delta):
    q = p + delta
    mean = (p + q) / 2
    numerator = Z * sqrt(2 * mean * (1 - mean)) + POWER * sqrt(
        p * (1 - p) + q * (1 - q)
    )
    return ceil((numerator / delta) ** 2)


def wilson(p, n):
    center = p + Z**2 / (2 * n)
    width = Z * sqrt(p * (1 - p) / n + Z**2 / (4 * n**2))
    scale = 1 + Z**2 / n
    return (center - width) / scale, (center + width) / scale


def compare(groups):
    a, b = groups
    if not a["n"] or not b["n"]:
        return None
    p, q = a["clicks"] / a["n"], b["clicks"] / b["n"]
    al, ah = wilson(p, a["n"])
    bl, bh = wilson(q, b["n"])
    return {
        "effect": q - p,
        "low": q - p - hypot(q - bl, ah - p),
        "high": q - p + hypot(bh - q, p - al),
    }


def imbalance(a, b):
    """Two-sided exact binomial test at p=1/2, by symmetry of both tails."""
    n, k = a + b, min(a, b)
    term = 2 * exp(lgamma(n + 1) - lgamma(k + 1) - lgamma(n - k + 1) - n * log(2))
    prob = term
    while k and prob < 0.001 and term:
        term *= k / (n - k + 1)
        prob += term
        k -= 1
    return prob < 0.001
