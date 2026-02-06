"""Strategy scan: RS Rank / MRS / Trend / VCP.

注意：
- 掃描端 RS Rank 的分母固定使用「硬過濾後 universe」避免冷門股扭曲。
- 診斷端是否用硬過濾分母可由 config.DIAG_RS_RANK_USE_HARD_UNIVERSE 控制（在 diagnostics.py）。
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import date

from app.config import Config
from app.storage import Storage, DailyBar
from app.indicators import sma, roc, atr_pct, percentile_rank

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class SymbolScore:
    symbol: str
    market: str
    rs_rank: float
    mrs_hits: int
    trend_ok: bool
    vcp_ok: bool


def _hard_filter(cfg: Config, bars: list[DailyBar]) -> bool:
    if not bars:
        return False
    c = bars[-1].close
    if c < cfg.MIN_CLOSE_PRICE_TWD:
        return False
    # liquidity 5D
    last5 = bars[-5:] if len(bars) >= 5 else bars
    avg_vol = sum(b.volume for b in last5) / float(len(last5))
    avg_amt = sum(b.amount for b in last5) / float(len(last5))

    vol_ok = avg_vol >= cfg.MIN_AVG_VOL5_SHARES
    amt_ok = avg_amt >= cfg.MIN_AVG_AMT5_TWD

    if cfg.LIQUIDITY_MODE == "or":
        return bool(vol_ok or amt_ok)
    return bool(vol_ok and amt_ok)


def _trend_ok(cfg: Config, closes: list[float]) -> bool:
    ma_s = sma(closes, cfg.MA_SHORT)
    ma_l = sma(closes, cfg.MA_LONG)
    if ma_s != ma_s or ma_l != ma_l:
        return False
    return ma_s > ma_l and closes[-1] > ma_l


def _vcp_ok(cfg: Config, highs: list[float], lows: list[float], closes: list[float]) -> bool:
    # Simple VCP proxy: recent volatility contracted.
    if len(closes) < cfg.VCP_LOOKBACK_DAYS + 15:
        return False
    recent = closes[-cfg.VCP_LOOKBACK_DAYS :]
    # Require price above MA20 to avoid dead cat
    if sma(closes, cfg.MA_SHORT) != sma(closes, cfg.MA_SHORT):
        return False
    if closes[-1] < sma(closes, cfg.MA_SHORT):
        return False
    ap = atr_pct(highs, lows, closes, length=14)
    if ap != ap:
        return False
    return ap <= cfg.VCP_ATR_PCT_MAX


def _rs_value(cfg: Config, stock_closes: list[float], bench_closes: list[float]) -> float:
    s = roc(stock_closes, cfg.RS_LOOKBACK_DAYS)
    b = roc(bench_closes, cfg.RS_LOOKBACK_DAYS)
    if s != s or b != b:
        return float("nan")
    return s - b


def scan_day(store: Storage, cfg: Config, d: date) -> tuple[list[SymbolScore], dict[str, list[str]]]:
    end_d = d.isoformat()
    universe = store.get_universe()

    # Preload benchmark closes series for each market
    twii_series = store.get_benchmark_series("twii", end_d, cfg.RS_LOOKBACK_DAYS + 5)
    twoii_series = store.get_benchmark_series("twoii", end_d, cfg.RS_LOOKBACK_DAYS + 5)
    twii_closes = [v for _, v in twii_series]
    twoii_closes = [v for _, v in twoii_series]

    hard_candidates: list[tuple[str, str]] = []
    # First pass: hard filter
    for sym, market in universe:
        if any(sym.startswith(p) for p in cfg.UNIVERSE_EXCLUDE_PREFIXES):
            continue
        bars = store.get_bars(sym, end_d, limit=max(cfg.RS_LOOKBACK_DAYS, max(cfg.MRS_WINDOWS_DAYS)) + 80)
        if not bars:
            continue
        if _hard_filter(cfg, bars):
            hard_candidates.append((sym, market))

    # Compute RS values over hard universe only (per your preference)
    rs_vals: list[float] = []
    sym_rs: dict[str, float] = {}
    for sym, market in hard_candidates:
        bars = store.get_bars(sym, end_d, limit=cfg.RS_LOOKBACK_DAYS + 5)
        closes = [b.close for b in bars]
        bench = twii_closes if market == "TWSE" else twoii_closes
        if len(bench) < cfg.RS_LOOKBACK_DAYS + 1:
            continue
        v = _rs_value(cfg, closes, bench)
        sym_rs[sym] = v
        if v == v:
            rs_vals.append(v)

    results: list[SymbolScore] = []
    buckets: dict[str, list[str]] = {"TWSE": [], "TPEX": []}

    for sym, market in hard_candidates:
        bars = store.get_bars(sym, end_d, limit=max(cfg.MRS_WINDOWS_DAYS) + 80)
        closes = [b.close for b in bars]
        highs = [b.high for b in bars]
        lows = [b.low for b in bars]

        rs_val = sym_rs.get(sym, float("nan"))
        rs_rank = percentile_rank(rs_val, rs_vals)
        rs_pass = rs_rank >= (1.0 - cfg.RS_RANK_TOP_PCT)

        # MRS hits
        mrs_hits = 0
        mrs_vals_pop: dict[int, list[float]] = {}
        # Precompute population per window over hard universe for percentile
        for w in cfg.MRS_WINDOWS_DAYS:
            pop: list[float] = []
            for s2, m2 in hard_candidates:
                if m2 != market:
                    continue
                b2 = store.get_bars(s2, end_d, limit=w + 5)
                c2 = [x.close for x in b2]
                vv = roc(c2, w)
                if vv == vv:
                    pop.append(vv)
            mrs_vals_pop[w] = pop

        for w in cfg.MRS_WINDOWS_DAYS:
            vv = roc(closes, w)
            pr = percentile_rank(vv, mrs_vals_pop[w])
            if pr == pr and pr >= (1.0 - cfg.MRS_TOP_PCT):
                mrs_hits += 1

        trend_ok = _trend_ok(cfg, closes)
        vcp_ok = _vcp_ok(cfg, highs, lows, closes)

        if rs_pass and mrs_hits >= cfg.MTF_HITS_MIN and trend_ok and vcp_ok:
            buckets[market].append(sym)

        results.append(
            SymbolScore(
                symbol=sym,
                market=market,
                rs_rank=rs_rank,
                mrs_hits=mrs_hits,
                trend_ok=trend_ok,
                vcp_ok=vcp_ok,
            )
        )

    # Sort by RS rank desc
    results.sort(key=lambda x: (x.rs_rank if x.rs_rank == x.rs_rank else -1.0), reverse=True)
    return results, buckets
