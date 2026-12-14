# 本機更新指引（2026-12，給擁有者電腦上的 Claude Code）

Reply to the owner in Traditional Chinese. Do not write the owner's holdings into the repository.
Set `PYTHONUTF8=1` for every Python/twtm command (see `docs/claude-local-setup.md`).
The setup from `docs/claude-local-setup.md` is already done (see `docs/local-setup-status.md`).

## 1. Pull and test

```bash
git checkout claude/magical-meitner-8v4jjr
git pull
.venv/Scripts/python.exe -m pip install -e ".[dev]"
.venv/Scripts/python.exe -m pytest -q
```

All tests must pass (153 at the time of writing). Stop and report if they do not.

## 2. Run the update (first run is long)

Run `scripts\update.bat` (or the desktop shortcut). Since the last local update it also:

| Step | What | First run |
|---|---|---|
| 個股法人 | `twtm stocks inst` — per-stock institutional flows, backfills ~60 trading days | ~10–15 min |
| 大盤本益比 | `twtm valuation update` — month-end market PE since 2010 | ~40 min |
| schema | SQLite schema v6 → v8 (automatic) | — |

TWSE may block with HTTP 307. Both jobs are resumable: wait 10–20 minutes and rerun
`scripts\update.bat`; never lower request delays. If only the deploy step fails, run `scripts\deploy.bat`.

To run the long backfills separately first (optional):

```bash
.venv/Scripts/twtm.exe stocks inst
.venv/Scripts/twtm.exe valuation update
```

## 3. Check the site

After deploy, open the site and confirm:

- 強勢股: 規模 and 投信 20 日 columns; 「投信近 20 日常買」table; 產業分布 line.
- 法人買賣 (new tab): 一週／10 日／一個月 × 外資／投信 buy and sell tables have data.
- 個股查詢 (e.g. 2330): 市值排名, 近 20 日法人 line, SAR line and blue/red SAR dots on the chart,
  停損試算 has 單檔上限（%）and SAR 停損參考.
- 長線參考: three wave counts (主要／替代／杜金龍), 本益比河流圖 with 10–30× bands and a level table,
  景氣燈號 (still shows 尚未取得 unless step 4 is done).

## 4. Optional: business cycle signal (景氣燈號)

Still pending from `docs/claude-local-setup.md` Step 9: fetch NDC data automatically, or ask the owner
to download the CSV and run `twtm macro import-ndc <file.csv>`.

## 5. Report

Tell the owner (in Traditional Chinese): tests result, which steps succeeded, data dates
(`twtm prices check`, latest `inst_stock` and `market_valuation` dates), the site URL, and anything that failed.
Update `docs/local-setup-status.md` with a short dated note and push it.
