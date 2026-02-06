"""Market helpers: trading-day resolution and history backfill."""

from __future__ import annotations

import asyncio
import logging
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from app.config import Config
from app.storage import Storage
from app.data_sources.mops import fetch_universe
from app.data_sources.twse import fetch_twse_eod
from app.data_sources.tpex import fetch_tpex_eod

logger = logging.getLogger(__name__)


async def ensure_universe(store: Storage) -> None:
    existing = store.get_universe()
    if existing:
        return
    twse = await fetch_universe("TWSE")
    tpex = await fetch_universe("TPEX")
    store.upsert_universe([(s, "TWSE") for s in twse] + [(s, "TPEX") for s in tpex])
    logger.info("Universe loaded: TWSE=%d TPEX=%d", len(twse), len(tpex))


async def fetch_and_store_day(store: Storage, d: date) -> bool:
    # returns True if it looks like a trading day (any market has bars)
    tw_bars, twii = await fetch_twse_eod(d)
    tp_bars, twoii = await fetch_tpex_eod(d)

    if tw_bars:
        store.upsert_bars(tw_bars)
    if tp_bars:
        store.upsert_bars(tp_bars)

    if twii is not None or twoii is not None:
        store.upsert_benchmark(d.isoformat(), twii=twii, twoii=twoii)

    return bool(tw_bars or tp_bars)


async def ensure_history(store: Storage, end_d: date, lookback_days: int) -> None:
    # Backfill enough days for strategy lookbacks.
    # We backfill calendar days with a cap to avoid infinite loop.
    need = lookback_days + 5
    cur = end_d
    fetched = 0
    tries = 0

    while fetched < need and tries < 240:
        tries += 1
        d_str = cur.isoformat()
        have_tw = store.has_market_day("TWSE", d_str)
        have_tp = store.has_market_day("TPEX", d_str)
        if not (have_tw or have_tp):
            try:
                is_td = await fetch_and_store_day(store, cur)
                if is_td:
                    fetched += 1
            except Exception:
                logger.exception("Fetch day failed: %s", d_str)
        else:
            fetched += 1
        cur = cur - timedelta(days=1)


def last_closed_trading_date(now: datetime, tz: str) -> date:
    local = now.astimezone(ZoneInfo(tz))
    # TW stock market usually closed ~13:30
    cutoff = local.replace(hour=13, minute=30, second=0, microsecond=0)
    if local < cutoff:
        return (local.date() - timedelta(days=1))
    return local.date()


async def resolve_trading_date(store: Storage, target: date) -> date:
    # Ensure target is a trading day; if not, walk back.
    cur = target
    for _ in range(10):
        if store.has_market_day("TWSE", cur.isoformat()) or store.has_market_day("TPEX", cur.isoformat()):
            return cur
        try:
            is_td = await fetch_and_store_day(store, cur)
            if is_td:
                return cur
        except Exception:
            logger.exception("resolve_trading_date fetch failed")
        cur = cur - timedelta(days=1)
    return cur
