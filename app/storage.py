"""SQLite storage.

目標：
- Zeabur 友善（單檔 sqlite）
- 盡量避免重抓歷史資料
"""

from __future__ import annotations

import os
import sqlite3
from dataclasses import dataclass
from datetime import date
from typing import Iterable, Optional


@dataclass(frozen=True)
class DailyBar:
    symbol: str
    d: str  # YYYY-MM-DD
    open: float
    high: float
    low: float
    close: float
    volume: int  # shares
    amount: int  # TWD
    market: str  # TWSE/TPEX


class Storage:
    def __init__(self, path: str) -> None:
        self.path = path
        os.makedirs(os.path.dirname(path), exist_ok=True)
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.path)
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA synchronous=NORMAL")
        return conn

    def _init_db(self) -> None:
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS universe(
                  symbol TEXT PRIMARY KEY,
                  market TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS daily_prices(
                  symbol TEXT NOT NULL,
                  d TEXT NOT NULL,
                  open REAL NOT NULL,
                  high REAL NOT NULL,
                  low REAL NOT NULL,
                  close REAL NOT NULL,
                  volume INTEGER NOT NULL,
                  amount INTEGER NOT NULL,
                  market TEXT NOT NULL,
                  PRIMARY KEY(symbol, d)
                );

                CREATE TABLE IF NOT EXISTS benchmark_close(
                  d TEXT PRIMARY KEY,
                  twii REAL,
                  twoii REAL
                );

                CREATE TABLE IF NOT EXISTS kv(
                  k TEXT PRIMARY KEY,
                  v TEXT NOT NULL
                );
                """
            )

    def upsert_universe(self, rows: Iterable[tuple[str, str]]) -> None:
        with self._connect() as conn:
            conn.executemany(
                "INSERT OR REPLACE INTO universe(symbol, market) VALUES(?, ?)",
                list(rows),
            )

    def get_universe(self) -> list[tuple[str, str]]:
        with self._connect() as conn:
            cur = conn.execute("SELECT symbol, market FROM universe")
            return [(r[0], r[1]) for r in cur.fetchall()]

    def upsert_bars(self, bars: Iterable[DailyBar]) -> None:
        data = [
            (
                b.symbol,
                b.d,
                b.open,
                b.high,
                b.low,
                b.close,
                int(b.volume),
                int(b.amount),
                b.market,
            )
            for b in bars
        ]
        if not data:
            return
        with self._connect() as conn:
            conn.executemany(
                """
                INSERT OR REPLACE INTO daily_prices
                (symbol, d, open, high, low, close, volume, amount, market)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                data,
            )

    def has_market_day(self, market: str, d: str) -> bool:
        with self._connect() as conn:
            cur = conn.execute(
                "SELECT 1 FROM daily_prices WHERE market=? AND d=? LIMIT 1",
                (market, d),
            )
            return cur.fetchone() is not None

    def get_bars(self, symbol: str, end_d: str, limit: int) -> list[DailyBar]:
        with self._connect() as conn:
            cur = conn.execute(
                """
                SELECT symbol,d,open,high,low,close,volume,amount,market
                FROM daily_prices
                WHERE symbol=? AND d<=?
                ORDER BY d DESC
                LIMIT ?
                """,
                (symbol, end_d, limit),
            )
            rows = cur.fetchall()
        out: list[DailyBar] = []
        for r in reversed(rows):
            out.append(
                DailyBar(
                    symbol=r[0],
                    d=r[1],
                    open=float(r[2]),
                    high=float(r[3]),
                    low=float(r[4]),
                    close=float(r[5]),
                    volume=int(r[6]),
                    amount=int(r[7]),
                    market=r[8],
                )
            )
        return out

    def upsert_benchmark(self, d: str, twii: Optional[float], twoii: Optional[float]) -> None:
        # Avoid overwriting existing non-null value with null
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO benchmark_close(d, twii, twoii)
                VALUES (?, ?, ?)
                ON CONFLICT(d) DO UPDATE SET
                  twii = COALESCE(excluded.twii, benchmark_close.twii),
                  twoii = COALESCE(excluded.twoii, benchmark_close.twoii)
                """,
                (d, twii, twoii),
            )

    def get_benchmark_series(self, which: str, end_d: str, limit: int) -> list[tuple[str, float]]:
        if which not in ("twii", "twoii"):
            raise ValueError("which must be twii or twoii")
        with self._connect() as conn:
            cur = conn.execute(
                f"SELECT d, {which} FROM benchmark_close WHERE d<=? AND {which} IS NOT NULL ORDER BY d DESC LIMIT ?",
                (end_d, limit),
            )
            rows = cur.fetchall()
        return [(r[0], float(r[1])) for r in reversed(rows)]

    def kv_get(self, k: str) -> Optional[str]:
        with self._connect() as conn:
            cur = conn.execute("SELECT v FROM kv WHERE k=?", (k,))
            row = cur.fetchone()
            return None if row is None else str(row[0])

    def kv_set(self, k: str, v: str) -> None:
        with self._connect() as conn:
            conn.execute("INSERT OR REPLACE INTO kv(k, v) VALUES(?, ?)", (k, v))
