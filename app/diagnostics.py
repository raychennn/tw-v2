"""Diagnostics for /yymmdd SYMBOL.

重點：
- 預設只顯示策略條件（DIAG_STRATEGY_ONLY=True）
- RS Rank 分母可用 DIAG_RS_RANK_USE_HARD_UNIVERSE 切換
"""

from __future__ import annotations

from datetime import date
from typing import Dict, List

from app.config import Config
from app.storage import Storage, DailyBar
from app.indicators import sma, roc, atr_pct, percentile_rank
from app.strategy import _hard_filter, _trend_ok, _vcp_ok, _rs_value


def _fmt_bool(ok: bool) -> str:
    return "✅" if ok else "❌"


def diagnose_symbol(store: Storage, cfg: Config, d: date, symbol: str) -> str:
    end_d = d.isoformat()
    # Determine market
    uni = dict(store.get_universe())
    market = uni.get(symbol)
    if not market:
        return f"找不到 {symbol}（不在 universe）"

    bars = store.get_bars(symbol, end_d, limit=max(cfg.RS_LOOKBACK_DAYS, max(cfg.MRS_WINDOWS_DAYS)) + 120)
    if not bars:
        return f"{symbol} 在 {end_d} 前沒有價格資料"

    closes = [b.close for b in bars]
    highs = [b.high for b in bars]
    lows = [b.low for b in bars]

    # universe set for RS rank distribution
    universe = store.get_universe()
    hard_syms: list[str] = []
    all_syms: list[str] = []

    for sym, m in universe:
        if m != market:
            continue
        if any(sym.startswith(p) for p in cfg.UNIVERSE_EXCLUDE_PREFIXES):
            continue
        b2 = store.get_bars(sym, end_d, limit=max(cfg.RS_LOOKBACK_DAYS, max(cfg.MRS_WINDOWS_DAYS)) + 120)
        if not b2:
            continue
        all_syms.append(sym)
        if _hard_filter(cfg, b2):
            hard_syms.append(sym)

    use_hard = cfg.DIAG_RS_RANK_USE_HARD_UNIVERSE
    base_syms = hard_syms if use_hard else all_syms

    # benchmark
    if market == "TWSE":
        bench_series = store.get_benchmark_series("twii", end_d, cfg.RS_LOOKBACK_DAYS + 5)
    else:
        bench_series = store.get_benchmark_series("twoii", end_d, cfg.RS_LOOKBACK_DAYS + 5)
    bench_closes = [v for _, v in bench_series]

    rs_pop: list[float] = []
    sym_rs: float = float("nan")
    if len(bench_closes) >= cfg.RS_LOOKBACK_DAYS + 1:
        # build population
        for sym in base_syms:
            b2 = store.get_bars(sym, end_d, limit=cfg.RS_LOOKBACK_DAYS + 5)
            c2 = [x.close for x in b2]
            v = _rs_value(cfg, c2, bench_closes)
            if v == v:
                rs_pop.append(v)
            if sym == symbol:
                sym_rs = v

    rs_rank = percentile_rank(sym_rs, rs_pop)
    rs_pass = rs_rank == rs_rank and rs_rank >= (1.0 - cfg.RS_RANK_TOP_PCT)

    # MRS per window
    mrs_hits = 0
    mrs_checks: list[str] = []
    for w in cfg.MRS_WINDOWS_DAYS:
        pop: list[float] = []
        for sym in base_syms:
            b2 = store.get_bars(sym, end_d, limit=w + 5)
            c2 = [x.close for x in b2]
            vv = roc(c2, w)
            if vv == vv:
                pop.append(vv)
        vv_self = roc(closes, w)
        pr = percentile_rank(vv_self, pop)
        ok = pr == pr and pr >= (1.0 - cfg.MRS_TOP_PCT)
        if ok:
            mrs_hits += 1
        mrs_checks.append(f"{_fmt_bool(ok)} MRS({w}D) gate Top {int(cfg.MRS_TOP_PCT*100)}% | pr={pr:.3f}")

    mtf_ok = mrs_hits >= cfg.MTF_HITS_MIN
    trend_ok = _trend_ok(cfg, closes)
    vcp_ok = _vcp_ok(cfg, highs, lows, closes)

    lines: list[str] = []
    lines.append(f"📅 {end_d} | {market}:{symbol}")

    if not cfg.DIAG_STRATEGY_ONLY:
        hard_ok = _hard_filter(cfg, bars)
        lines.append("")
        lines.append("# 硬過濾（可在 config.py 調整）")
        lines.append(f"{_fmt_bool(hard_ok)} Hard filters pass")

    lines.append("")
    lines.append("# 策略條件")
    lines.append(f"{_fmt_bool(rs_pass)} RS Rank gate Top {int(cfg.RS_RANK_TOP_PCT*100)}% | rank={rs_rank:.3f} | base={'HARD' if use_hard else 'FULL'}")
    lines.extend(mrs_checks)
    lines.append(f"{_fmt_bool(mtf_ok)} MTF hits >= {cfg.MTF_HITS_MIN} | hits={mrs_hits}/{len(cfg.MRS_WINDOWS_DAYS)}")
    lines.append(f"{_fmt_bool(trend_ok)} Trend (MA{cfg.MA_SHORT} > MA{cfg.MA_LONG} & Close > MA{cfg.MA_LONG})")
    lines.append(f"{_fmt_bool(vcp_ok)} VCP (ATR% <= {cfg.VCP_ATR_PCT_MAX} & Close > MA{cfg.MA_SHORT})")

    return "\n".join(lines)
