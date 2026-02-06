"""TPEX EOD data.

使用 stk_quote_result.php（o=json）一次抓全市場。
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


def _to_roc(d: date) -> str:
    # 2026-02-06 -> 115/02/06
    roc_year = d.year - 1911
    return f"{roc_year:03d}/{d.month:02d}/{d.day:02d}"


async def fetch_tpex_eod(d: date) -> tuple[list[DailyBar], Optional[float]]:
    roc = _to_roc(d)
    url = f"https://www.tpex.org.tw/web/stock/aftertrading/daily_close_quotes/stk_quote_result.php?l=zh-tw&d={roc}&o=json"
    js: Any = await fetch_json(url, timeout=30)
    if js.get("iTotalRecords") in (0, "0") and not js.get("aaData"):
        return ([], None)

    rows = js.get("aaData") or []
    bars: list[DailyBar] = []

    # aaData columns (commonly):
    # 0=代號,1=名稱,2=收盤,3=漲跌,4=開盤,5=最高,6=最低,7=均價,8=成交股數,9=成交金額,...
    for r in rows:
        if not r or len(r) < 10:
            continue
        sym = (r[0] or "").strip()
        if not sym.isdigit() or len(sym) != 4:
            continue
        c = _clean_num(r[2])
        o = _clean_num(r[4])
        h = _clean_num(r[5])
        l = _clean_num(r[6])
        vol = _clean_int(r[8])
        amt = _clean_int(r[9])
        if c != c:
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
                market="TPEX",
            )
        )

    # Best-effort: OTC index close from open data (may change; robust parse)
    twoii_close: Optional[float] = None
    try:
        od = await fetch_json("https://www.tpex.org.tw/openapi/v1/tpex_mainboard_daily_close", timeout=30)
        # Some openapi returns list of dicts with 'date' and 'Close' etc.
        if isinstance(od, list):
            target = d.strftime("%Y/%m/%d")
            for item in od:
                if str(item.get("Date") or item.get("date") or "") == target:
                    v = item.get("Close") or item.get("close")
                    if v is not None:
                        twoii_close = float(str(v).replace(",", ""))
                        break
    except Exception:
        twoii_close = None

    return (bars, twoii_close)
