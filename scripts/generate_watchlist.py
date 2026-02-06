"""Generate TradingView watchlist files.

Designed for GitHub Actions:
- uses sqlite cache under .cache/state.db (or BOT_DB_PATH)
- skips commit if no changes
"""

from __future__ import annotations

import argparse
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from app.config import Config
from app.storage import Storage
from app.market import ensure_universe, ensure_history, last_closed_trading_date, resolve_trading_date
from app.strategy import scan_day
from app.watchlist import export_tradingview_txt


async def _run(out_dir: Path) -> dict[str, Path]:
    cfg = Config.from_env() if ("TG_TOKEN" in __import__("os").environ and "TG_CHAT_ID" in __import__("os").environ) else Config(TG_TOKEN="dummy", TG_CHAT_ID="dummy")
    # For Actions we don't need Telegram; DB path via env BOT_DB_PATH or default .cache
    db_path = __import__("os").getenv("BOT_DB_PATH", str(out_dir / "state.db"))
    store = Storage(db_path)

    await ensure_universe(store)
    now = datetime.now(tz=ZoneInfo(cfg.TZ))
    target = last_closed_trading_date(now, cfg.TZ)
    td = await resolve_trading_date(store, target)

    await ensure_history(store, td, lookback_days=max(cfg.RS_LOOKBACK_DAYS, max(cfg.MRS_WINDOWS_DAYS)) + cfg.VCP_LOOKBACK_DAYS)

    _scores, buckets = scan_day(store, cfg, td)
    tw_syms = buckets["TWSE"]
    tp_syms = buckets["TPEX"]

    return export_tradingview_txt(out_dir, tw_syms, tp_syms)


def main() -> None:
    import asyncio

    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=".cache", help="output directory")
    args = ap.parse_args()
    out_dir = Path(args.out)

    asyncio.run(_run(out_dir))


if __name__ == "__main__":
    main()
