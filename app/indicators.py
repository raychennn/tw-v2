"""Pure-Python indicators (no pandas)."""

from __future__ import annotations

import math
from typing import Iterable, Sequence


def sma(values: Sequence[float], length: int) -> float:
    if length <= 0 or len(values) < length:
        return float("nan")
    return sum(values[-length:]) / float(length)


def roc(values: Sequence[float], lookback: int) -> float:
    if lookback <= 0 or len(values) <= lookback:
        return float("nan")
    base = values[-lookback - 1]
    if base == 0:
        return float("nan")
    return (values[-1] / base) - 1.0


def true_range(h: float, l: float, prev_c: float) -> float:
    return max(h - l, abs(h - prev_c), abs(l - prev_c))


def atr_pct(highs: Sequence[float], lows: Sequence[float], closes: Sequence[float], length: int = 14) -> float:
    if len(closes) < length + 1:
        return float("nan")
    trs = []
    for i in range(-length, 0):
        tr = true_range(highs[i], lows[i], closes[i - 1])
        trs.append(tr)
    atr = sum(trs) / float(length)
    c = closes[-1]
    if c == 0:
        return float("nan")
    return (atr / c) * 100.0


def percentile_rank(value: float, population: Sequence[float]) -> float:
    # returns rank in [0,1]; higher means stronger
    vals = [v for v in population if v == v]
    if not vals:
        return float("nan")
    less = sum(1 for v in vals if v < value)
    eq = sum(1 for v in vals if v == value)
    return (less + 0.5 * eq) / float(len(vals))
