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

All tests must pass (182 at the time of writing). Stop and report if they do not.

## 2. Run the update (first run is long)

Run `scripts\update.bat` (or the desktop shortcut). Since the last local update it also:

| Step | What | First run |
|---|---|---|
| 個股法人 | `twtm stocks inst` — per-stock institutional flows, backfills ~60 trading days | ~10–15 min |
| 大盤本益比 | `twtm valuation update` — month-end market PE since 2010 | ~40 min |
| 大盤籌碼 | `twtm chips update` — TAIFEX P/C ratio and large traders (3 years), margin/short/SBL balances for ~120 trading days | ~30 min |
| schema | SQLite schema v6 → v9 (automatic) | — |

TWSE may block with HTTP 307. Both jobs are resumable: wait 10–20 minutes and rerun
`scripts\update.bat`; never lower request delays. If only the deploy step fails, run `scripts\deploy.bat`.

To run the long backfills separately first (optional):

```bash
.venv/Scripts/twtm.exe stocks inst
.venv/Scripts/twtm.exe valuation update
.venv/Scripts/twtm.exe chips update
```

## 3. Check the site

After deploy, open the site and confirm:

- 強勢股: 規模 and 投信 20 日 columns; 「投信近 20 日常買」table; 產業分布 line.
- 市場總覽 → 大盤籌碼 (new): 融資餘額, 融資維持率（估算）上市 and 上櫃 values (typically ~140–180%),
  借券賣出餘額, 選擇權 Put/Call 比, 台指期大額交易人 cards each with a chart.
- 法人買賣 (new tab): 一週／10 日／一個月 × 外資／投信 buy and sell tables have data.
- 個股查詢 (e.g. 2330): 市值排名, 近 20 日法人 line, SAR line and blue/red SAR dots on the chart,
  停損試算 has 單檔上限（%）and SAR 停損參考.
- 長線參考: three wave counts (主要／替代／杜金龍), 本益比河流圖 with 10–30× bands and a level table,
  景氣燈號 (still shows 尚未取得 unless step 4 is done).

## 3b. Public homepage and the move of the private site to /app/ (needs the owner in Cloudflare)

The site root is now the public 「台股一週大事」 (week view of financial events), plus public `/calendar/` and
`/market/`. The private site moved to `/app/` (data under `/app/data/`).

Order matters — follow `docs/public-site.md` exactly:
1. Deploy the new build first (Access still locks the whole domain, so nothing leaks). Confirm `/app/` works after login.
2. Then walk the owner through adding a second Access application (`private-app`) for the private paths. Only after it is
   confirmed active, remove the whole-domain entry from the original application, keeping its `*` preview entry (old
   previews still contain the old root-level private data). Do not edit the whole-domain entry in place.
3. Verify without a login: `/`, `/calendar/`, `/market/` open; `/app/`, `/app/data/market.json`, `/data/market.json`
   and every preview URL ask for login.
4. Ask the owner to update bookmarks to `/app/`.

## 4. Optional: business cycle signal (景氣燈號)

Still pending from `docs/claude-local-setup.md` Step 9: fetch NDC data automatically, or ask the owner
to download the CSV and run `twtm macro import-ndc <file.csv>`.

## 5. Report

Tell the owner (in Traditional Chinese): tests result, which steps succeeded, data dates
(`twtm prices check`, latest `inst_stock`, `market_valuation`, `margin_market`, `opt_pcr` and `fut_large_trader` dates), the site URL, and anything that failed.
Update `docs/local-setup-status.md` with a short dated note and push it.
