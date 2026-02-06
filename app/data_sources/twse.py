"""TWSE EOD data via MI_INDEX.

一次抓全市場收盤行情（避免 per-symbol API）。
"""

from __future__ import annotations

from datetime import date
from typing import Any, Optional

from app.http_client import fetch_json
from app.storage import DailyBar


def _clean_num(s: str) -> float:
    s = (s or "").replace(",", "").replace("--", "").strip()
    if not s:
        return float("nan")
    try:
        return float(s)
    except Exception:
        return float("nan")


def _clean_int(s: str) -> int:
    s = (s or "").replace(",", "").replace("--", "").strip()
    if not s:
        return 0
    try:
        return int(float(s))
    except Exception:
        return 0


async def fetch_twse_eod(d: date) -> tuple[list[DailyBar], Optional[float]]:
    ymd = d.strftime("%Y%m%d")
    url = f"https://www.twse.com.tw/exchangeReport/MI_INDEX?response=json&date={ymd}&type=ALLBUT0999"
    js: Any = await fetch_json(url, timeout=30)
    if js.get("stat") != "OK":
        return ([], None)

    bars: list[DailyBar] = []
    twii_close: Optional[float] = None

    # Locate tables by headers
    tables = js.get("tables") or []
    for t in tables:
        fields = t.get("fields") or []
        data = t.get("data") or []
        if "證券代號" in fields and "收盤價" in fields and "成交股數" in fields:
            idx_sym = fields.index("證券代號")
            idx_open = fields.index("開盤價") if "開盤價" in fields else None
            idx_high = fields.index("最高價") if "最高價" in fields else None
            idx_low = fields.index("最低價") if "最低價" in fields else None
            idx_close = fields.index("收盤價")
            idx_vol = fields.index("成交股數")
            idx_amt = fields.index("成交金額") if "成交金額" in fields else None

            for row in data:
                sym = (row[idx_sym] or "").strip()
                if not sym.isdigit() or len(sym) != 4:
                    continue
                o = _clean_num(row[idx_open]) if idx_open is not None else float("nan")
                h = _clean_num(row[idx_high]) if idx_high is not None else float("nan")
                l = _clean_num(row[idx_low]) if idx_low is not None else float("nan")
                c = _clean_num(row[idx_close])
                vol = _clean_int(row[idx_vol])
                amt = _clean_int(row[idx_amt]) if idx_amt is not None else 0
                if c != c:  # NaN
                    continue
                bars.append(
                    DailyBar(
                        symbol=sym,
                        d=d.isoformat(),
                        open=float(o if o == o else c),
                        high=float(h if h == h else c),
                        low=float(l if l == l else c),
                        close=float(c),
                        volume=vol,
                        amount=amt,
                        market="TWSE",
                    )
                )

        # best-effort parse TWII close
        if "指數" in fields and "收盤指數" in fields:
            idx_name = fields.index("指數")
            idx_close = fields.index("收盤指數")
            for row in data:
                name = (row[idx_name] or "").strip()
                if "發行量加權股價指數" in name or name == "加權指數":
                    val = _clean_num(row[idx_close])
                    if val == val:
                        twii_close = float(val)
                        break

    return (bars, twii_close)
