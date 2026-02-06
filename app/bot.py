"""Telegram bot entrypoint.

依你規格：
- Asia/Taipei 14:30 daily scan（非交易日不推）
- /now：只用已收盤交易日
- /yymmdd：回到當天掃描
- /yymmdd SYMBOL：逐條策略條件 ✅/❌（預設不顯示硬過濾，由 config 控制）

注意：
- 不使用 python-telegram-bot JobQueue，避免你之前遇到的 NoneType.run_daily。
"""

from __future__ import annotations

import asyncio
import logging
import os
import re
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from telegram import Update
from telegram.constants import ParseMode
from telegram.ext import (
    ApplicationBuilder,
    CommandHandler,
    ContextTypes,
    MessageHandler,
    filters,
)

from app.config import Config
from app.storage import Storage
from app.market import ensure_universe, ensure_history, last_closed_trading_date, resolve_trading_date
from app.strategy import scan_day
from app.diagnostics import diagnose_symbol
from app.watchlist import export_tradingview_txt

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("tw-stock-bot")


def _parse_yymmdd(s: str) -> date:
    # yymmdd -> 20yy-mm-dd
    yy = int(s[0:2])
    mm = int(s[2:4])
    dd = int(s[4:6])
    return date(2000 + yy, mm, dd)


async def _send_text(ctx: ContextTypes.DEFAULT_TYPE, chat_id: str, text: str) -> None:
    # Telegram hard limit ~4096 chars; split safely
    MAX = 3800
    if len(text) <= MAX:
        await ctx.bot.send_message(chat_id=chat_id, text=text)
        return
    parts = []
    buf = ""
    for line in text.splitlines(True):
        if len(buf) + len(line) > MAX:
            parts.append(buf)
            buf = ""
        buf += line
    if buf:
        parts.append(buf)
    for p in parts:
        await ctx.bot.send_message(chat_id=chat_id, text=p)


async def cmd_now(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
    cfg: Config = ctx.application.bot_data["cfg"]
    store: Storage = ctx.application.bot_data["store"]

    now = datetime.now(tz=ZoneInfo(cfg.TZ))
    target = last_closed_trading_date(now, cfg.TZ)

    await ensure_universe(store)
    # Resolve to real trading day and backfill history
    td = await resolve_trading_date(store, target)
    await ensure_history(store, td, lookback_days=max(cfg.RS_LOOKBACK_DAYS, max(cfg.MRS_WINDOWS_DAYS)) + cfg.VCP_LOOKBACK_DAYS)

    scores, buckets = scan_day(store, cfg, td)
    tw_syms = buckets["TWSE"]
    tp_syms = buckets["TPEX"]

    msg = [f"📅 {td.isoformat()} /now", "", f"TWSE: {len(tw_syms)}", f"TPEX: {len(tp_syms)}"]
    await _send_text(ctx, cfg.TG_CHAT_ID, "\n".join(msg))

    out_dir = Path("/app/.cache")
    paths = export_tradingview_txt(out_dir, tw_syms, tp_syms)
    for p in paths.values():
        await ctx.bot.send_document(chat_id=cfg.TG_CHAT_ID, document=str(p))


async def cmd_start(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
    cfg: Config = ctx.application.bot_data["cfg"]
    await _send_text(ctx, cfg.TG_CHAT_ID, "Bot 已啟動。用 /now 或 /yymmdd /yymmdd symbol")


_cmd_re = re.compile(r"^/(\d{6})(?:\s+(\d{4}))?\s*$")


async def handle_dynamic_command(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
    if not update.message or not update.message.text:
        return
    text = update.message.text.strip()
    m = _cmd_re.match(text)
    if not m:
        return

    cfg: Config = ctx.application.bot_data["cfg"]
    store: Storage = ctx.application.bot_data["store"]

    yymmdd = m.group(1)
    sym = m.group(2)

    target = _parse_yymmdd(yymmdd)

    await ensure_universe(store)
    td = await resolve_trading_date(store, target)
    await ensure_history(store, td, lookback_days=max(cfg.RS_LOOKBACK_DAYS, max(cfg.MRS_WINDOWS_DAYS)) + cfg.VCP_LOOKBACK_DAYS)

    if sym:
        diag = diagnose_symbol(store, cfg, td, sym)
        await _send_text(ctx, cfg.TG_CHAT_ID, diag)
        return

    scores, buckets = scan_day(store, cfg, td)
    tw_syms = buckets["TWSE"]
    tp_syms = buckets["TPEX"]

    msg = [f"📅 {td.isoformat()} /{yymmdd}", "", f"TWSE: {len(tw_syms)}", f"TPEX: {len(tp_syms)}"]
    await _send_text(ctx, cfg.TG_CHAT_ID, "\n".join(msg))

    out_dir = Path("/app/.cache")
    paths = export_tradingview_txt(out_dir, tw_syms, tp_syms)
    for p in paths.values():
        await ctx.bot.send_document(chat_id=cfg.TG_CHAT_ID, document=str(p))


async def _schedule_loop(app) -> None:
    cfg: Config = app.bot_data["cfg"]
    store: Storage = app.bot_data["store"]
    tz = ZoneInfo(cfg.TZ)

    while True:
        now = datetime.now(tz=tz)
        run_at = now.replace(hour=cfg.SCHEDULE_HOUR, minute=cfg.SCHEDULE_MINUTE, second=0, microsecond=0)
        if run_at <= now:
            run_at = run_at + timedelta(days=1)
        sleep_s = (run_at - now).total_seconds()
        logger.info("Next scheduled run at %s (sleep %.1fs)", run_at.isoformat(), sleep_s)
        await asyncio.sleep(sleep_s)

        try:
            await ensure_universe(store)
            target = date.today()
            td = await resolve_trading_date(store, target)
            if td != target:
                logger.info("Not a trading day (%s). Skip push.", target)
                continue
            await ensure_history(store, td, lookback_days=max(cfg.RS_LOOKBACK_DAYS, max(cfg.MRS_WINDOWS_DAYS)) + cfg.VCP_LOOKBACK_DAYS)
            scores, buckets = scan_day(store, cfg, td)
            tw_syms = buckets["TWSE"]
            tp_syms = buckets["TPEX"]

            msg = [f"📅 {td.isoformat()} 定時掃描", "", f"TWSE: {len(tw_syms)}", f"TPEX: {len(tp_syms)}"]
            await app.bot.send_message(chat_id=cfg.TG_CHAT_ID, text="\n".join(msg))

            out_dir = Path("/app/.cache")
            paths = export_tradingview_txt(out_dir, tw_syms, tp_syms)
            for p in paths.values():
                await app.bot.send_document(chat_id=cfg.TG_CHAT_ID, document=str(p))
        except Exception:
            logger.exception("Scheduled run failed")


async def main() -> None:
    cfg = Config.from_env()
    store = Storage(cfg.DB_PATH)

    app = ApplicationBuilder().token(cfg.TG_TOKEN).build()
    app.bot_data["cfg"] = cfg
    app.bot_data["store"] = store

    app.add_handler(CommandHandler("start", cmd_start))
    app.add_handler(CommandHandler("now", cmd_now))

    # Dynamic commands: /yymmdd or /yymmdd symbol
    app.add_handler(MessageHandler(filters.COMMAND, handle_dynamic_command))

    await app.initialize()
    await app.start()
    await app.updater.start_polling(drop_pending_updates=True)

    # Scheduler loop
    asyncio.create_task(_schedule_loop(app))

    # Keep running
    await asyncio.Event().wait()


if __name__ == "__main__":
    asyncio.run(main())
