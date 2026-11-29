"""cs2.model's map distribution under Valorant's rules.

Regulation is the same (first to 13, 24 rounds). At 12-12 Valorant plays
overtime in pairs of rounds until one team leads by two, with no cap:
(14+n, 12+n) after n drawn pairs, P = tie * (2pq)^n * p^2.
"""
from functools import lru_cache
from math import comb

import numpy as np
from scipy import stats

MAX_PAIRS = 12
N_Q = 48


def scores():
    out = [(13, k) for k in range(12)] + [(k, 13) for k in range(12)]
    for n in range(MAX_PAIRS):
        out += [(14 + n, 12 + n), (12 + n, 14 + n)]
    return out


SCORES = scores()
INDEX = {s: i for i, s in enumerate(SCORES)}
T1 = np.array([s[0] for s in SCORES])
T2 = np.array([s[1] for s in SCORES])
TOTAL = T1 + T2


def _given_p(p):
    q = 1 - p
    cols = [comb(12 + k, k) * p ** 13 * q ** k for k in range(12)]
    cols += [comb(12 + k, k) * q ** 13 * p ** k for k in range(12)]
    tie = comb(24, 12) * p ** 12 * q ** 12
    for n in range(MAX_PAIRS):
        reach = tie * (2 * p * q) ** n
        cols += [reach * p * p, reach * q * q]
    out = np.stack(cols, axis=1)
    return out / out.sum(axis=1, keepdims=True)


@lru_cache(maxsize=8192)
def _dist(m, kappa):
    u = (np.arange(N_Q) + 0.5) / N_Q
    p = np.clip(stats.beta.ppf(u, m * kappa, (1 - m) * kappa), 1e-4, 1 - 1e-4)
    return _given_p(p).mean(axis=0)


def score_dist(m, kappa):
    return _dist(round(float(m), 3), round(float(kappa), 1))
