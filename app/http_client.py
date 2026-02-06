"""Minimal HTTP client using stdlib.

- 無額外依賴（避免 requests）
- 支援 retry + exponential backoff
- 用 asyncio.to_thread 包住阻塞 I/O，避免 event loop 卡住
"""

from __future__ import annotations

import asyncio
import json
import time
import urllib.request
from dataclasses import dataclass
from typing import Any, Optional


@dataclass(frozen=True)
class HttpResponse:
    url: str
    status: int
    body: bytes


class HttpError(RuntimeError):
    pass


def _fetch_bytes(url: str, timeout: float) -> HttpResponse:
    req = urllib.request.Request(url, headers={"User-Agent": "tw-stock-bot/1.0"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        body = resp.read()
        status = getattr(resp, "status", 200)
        return HttpResponse(url=url, status=status, body=body)


async def fetch_bytes(
    url: str,
    timeout: float = 20.0,
    retries: int = 4,
    backoff: float = 0.8,
) -> HttpResponse:
    last_err: Optional[Exception] = None
    for i in range(retries + 1):
        try:
            return await asyncio.to_thread(_fetch_bytes, url, timeout)
        except Exception as e:  # noqa: BLE001
            last_err = e
            if i >= retries:
                break
            time.sleep(backoff * (2**i))
    raise HttpError(f"HTTP fetch failed: {url} err={last_err}")


async def fetch_json(url: str, timeout: float = 20.0) -> Any:
    resp = await fetch_bytes(url, timeout=timeout)
    if resp.status >= 400:
        raise HttpError(f"HTTP {resp.status}: {url}")
    return json.loads(resp.body.decode("utf-8", errors="replace"))
