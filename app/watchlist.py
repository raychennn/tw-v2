"""Watchlist export for TradingView."""

from __future__ import annotations

from pathlib import Path


def export_tradingview_txt(out_dir: Path, twse_syms: list[str], tpex_syms: list[str]) -> dict[str, Path]:
    out_dir.mkdir(parents=True, exist_ok=True)

    tv_path = out_dir / "watchlist_tv.txt"
    tv_lines_path = out_dir / "watchlist_tv_lines.txt"
    readable_path = out_dir / "watchlist_readable.txt"

    tw_line = ",".join([f"TWSE:{s}" for s in twse_syms])
    tp_line = ",".join([f"TPEX:{s}" for s in tpex_syms])

    tv_path.write_text(tw_line + "\n" + tp_line + "\n", encoding="utf-8")

    lines = [*(f"TWSE:{s}" for s in twse_syms), *(f"TPEX:{s}" for s in tpex_syms)]
    tv_lines_path.write_text("\n".join(lines) + "\n", encoding="utf-8")

    readable = [
        "# TWSE",
        *twse_syms,
        "",
        "# TPEX",
        *tpex_syms,
        "",
    ]
    readable_path.write_text("\n".join(readable), encoding="utf-8")

    return {"tv": tv_path, "tv_lines": tv_lines_path, "readable": readable_path}
