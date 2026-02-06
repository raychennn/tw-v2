# TW Stock Scanner Bot (TWSE + TPEX)

台股（上市 TWSE + 上櫃 TPEX）收盤後自動掃描、輸出 TradingView watchlist，並透過 Telegram Bot 推送結果。

## 功能
- Universe：TWSE 普通股 + TPEX 普通股（MOPS OpenData）
- Benchmark 分流：TWSE 用 ^TWII、TPEX 用 ^TWOII（用各自指數做 RS）
- 每日排程：Asia/Taipei 14:30 盤後自動掃描（若非交易日則不推播）
- 指令：
  - `/now`：使用最近一個「已收盤」交易日掃描
  - `/<yymmdd>`：回到指定日期掃描（例如 `/260103`）
  - `/<yymmdd> <symbol>`：回到指定日期檢查單一股票（例如 `/260103 2330`），逐條條件 ✅/❌

## 重要設定（app/config.py）
你要求新增的兩個開關已加入並有中文備註：
- `DIAG_RS_RANK_USE_HARD_UNIVERSE = False`
  - 只影響「診斷模式」(`/yymmdd symbol`) 的 RS Rank 分母
  - True：用硬過濾後 universe；False：用完整 universe
- `DIAG_STRATEGY_ONLY = True`
  - True：`/yymmdd symbol` 輸出只顯示策略條件（RS/MRS/VCP/Trend...），完全不顯示硬過濾（價格/量/額/Universe）

> **掃描端**（每日排程、/now、/yymmdd掃描）RS Rank 一律用「硬過濾後 universe」，避免冷門股扭曲分布。

## Zeabur 部署
### 環境變數
- `TG_TOKEN`：Bot token
- `TG_CHAT_ID`：要推送的 chat id

### 建議
- 掛 PV 到 `/app/data`，讓 sqlite DB 能持久化（預設 DB 路徑：`/app/data/state.db`）

## GitHub Actions：每日更新 watchlist
- workflow：`.github/workflows/daily_watchlist.yml`
- 會在排程時間自動執行 `scripts/generate_watchlist.py`
- 若 watchlist 檔案有變更則自動 commit & push

