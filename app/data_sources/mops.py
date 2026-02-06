"""Universe from MOPS open data.

使用 t187ap03_L / t187ap03_O 的基本資料取得公司代號。
"""

from __future__ import annotations

import csv
from io import StringIO
from typing import Iterable

from app.http_client import fetch_bytes


async def fetch_universe(market: str) -> list[str]:
    if market == "TWSE":
        url = "https://mopsfin.twse.com.tw/opendata/t187ap03_L.csv"
    elif market == "TPEX":
        url = "https://mopsfin.twse.com.tw/opendata/t187ap03_O.csv"
    else:
        raise ValueError("market must be TWSE or TPEX")

    resp = await fetch_bytes(url, timeout=30)
    text = resp.body.decode("utf-8-sig", errors="replace")
    f = StringIO(text)
    reader = csv.reader(f)

    symbols: list[str] = []
    header_seen = False
    for row in reader:
        if not row:
            continue
        if not header_seen:
            header_seen = True
            continue
        # 常見欄位：公司代號,公司名稱,...
        sym = (row[0] or "").strip()
        if sym and sym.isdigit():
            symbols.append(sym)
    return sorted(set(symbols))
