"""Configuration for TW stock scanner bot.

所有可調參數集中在此檔，避免改動主程式。
"""

from __future__ import annotations

from dataclasses import dataclass
import os


@dataclass(frozen=True)
class Config:
    # --- Telegram ---
    TG_TOKEN: str
    TG_CHAT_ID: str

    # --- Storage ---
    DB_PATH: str = os.getenv("BOT_DB_PATH", "/app/data/state.db")

    # --- Timezone / schedule ---
    TZ: str = "Asia/Taipei"
    SCHEDULE_HOUR: int = 14
    SCHEDULE_MINUTE: int = 30

    # --- Universe (hard filters) ---
    MIN_CLOSE_PRICE_TWD: float = 20.0
    MIN_AVG_VOL5_SHARES: int = 500_000  # 500 張（1張=1000股）
    MIN_AVG_AMT5_TWD: int = 30_000_000
    LIQUIDITY_MODE: str = "or"  # "or"：量或額任一達標即保留；"and"：兩者都要達標

    UNIVERSE_EXCLUDE_PREFIXES: tuple[str, ...] = ("91",)  # 先排除 TDR/DR 常見前綴

    # --- Strategy parameters ---
    RS_LOOKBACK_DAYS: int = 60
    RS_RANK_TOP_PCT: float = 0.10  # Top 10%

    # MRS = multiple RS windows; we keep it simple on daily data
    MRS_WINDOWS_DAYS: tuple[int, ...] = (5, 20, 60)
    MRS_TOP_PCT: float = 0.10
    MTF_HITS_MIN: int = 2  # 命中幾個 MRS window 才算通過 gate

    # Trend filter (daily)
    MA_SHORT: int = 20
    MA_LONG: int = 60

    # VCP (simple / pragmatic)
    VCP_LOOKBACK_DAYS: int = 30
    VCP_ATR_PCT_MAX: float = 6.0  # 近端 ATR% 上限（越小越收斂）

    # --- Diagnostics toggles ---
    # 你指定新增：
    # DIAG_RS_RANK_USE_HARD_UNIVERSE
    # - 只影響 /yymmdd symbol 診斷時 RS Rank 的「分母」
    # - True：用硬過濾後 universe；False：用完整 universe（方便你調硬過濾做回測）
    DIAG_RS_RANK_USE_HARD_UNIVERSE: bool = False

    # 你指定新增：
    # DIAG_STRATEGY_ONLY
    # - True：/yymmdd symbol 只顯示策略條件（RS/MRS/VCP/Trend…），完全不顯示硬過濾
    # - False：才會附上硬過濾段（除錯用）
    DIAG_STRATEGY_ONLY: bool = True

    @staticmethod
    def from_env() -> "Config":
        token = os.getenv("TG_TOKEN", "").strip()
        chat_id = os.getenv("TG_CHAT_ID", "").strip()
        if not token or not chat_id:
            raise RuntimeError("Missing TG_TOKEN or TG_CHAT_ID env var")
        return Config(TG_TOKEN=token, TG_CHAT_ID=chat_id)
