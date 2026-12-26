# Local setup runbook (for Claude Code on the owner's Windows PC)

You are Claude Code running on the project owner's own Windows computer. Your job is to get
this project running locally and deploy its private website to Cloudflare Pages, following
the steps below in order. The owner speaks Traditional Chinese: **talk to them in Traditional
Chinese**, keep messages short, and tell them clearly when a step needs their hands.

Background: `README.md` (what the project is), `docs/deploy.md` (the same steps written for a
human), `docs/strategy-momentum-swing.md` (site rules). You do not need to read the research
reports.

## Ground rules

- Work in the repository on branch `claude/magical-meitner-8v4jjr`. Do not create other
  branches, do not push, do not open pull requests unless the owner asks.
- Never commit `data/` (SQLite database, logs) or `site/` (generated website). Both are in
  `.gitignore`; keep it that way.
- Do not edit research configs (`src/twtm/signals/*.toml`) or reports (`reports/`).
- The database is `data/twtm.db` (default). Do not delete it once backfill has started.
- Use the virtualenv's executables explicitly so commands work in Git Bash, PowerShell and
  cmd alike: `.venv/Scripts/python.exe` and `.venv/Scripts/twtm.exe`.
- Long data jobs are **resumable**. If a run stops with `HTTP 307` from `twse.com.tw`, that is
  the TWSE firewall rate limit: wait 3-5 minutes and run the same command again; it continues
  where it stopped. Do not lower the request delays in `src/twtm/http.py`.
- Set `PYTHONUTF8=1` for every Python/twtm command (Windows console encoding otherwise breaks
  on some characters). In PowerShell: `$env:PYTHONUTF8=1`; in Git Bash: `export PYTHONUTF8=1`.
- If the owner gives you their stock holdings, use them only in the conversation. Never write
  them into the repository.

## Step 0 — Prerequisites

Check versions:

```bash
python --version
node --version
git --version
```

Required: Python 3.11+, Node.js 18+ (LTS), Git. If one is missing, you may install it with
winget after telling the owner (they must approve the installer prompt):

```bash
winget install -e --id Python.Python.3.12
winget install -e --id OpenJS.NodeJS.LTS
winget install -e --id Git.Git
```

After installing, the owner may need to restart the terminal / Claude Code so PATH updates.
If `python` opens the Microsoft Store, the PATH entry is missing: ask the owner to rerun the
Python installer → Modify → enable "Add python.exe to PATH", or disable the "App execution
aliases" for python in Windows Settings.

## Step 1 — Get the code

If you are not already inside a clone of this repository, clone it (the repo may be private;
Git Credential Manager will open a browser for the owner to sign in to GitHub — tell them):

```bash
git clone --branch claude/magical-meitner-8v4jjr https://github.com/gigd123/tw-trend-monitor.git
cd tw-trend-monitor
```

If already cloned: `git checkout claude/magical-meitner-8v4jjr` and `git pull`.

## Step 2 — Python environment and tests

```bash
python -m venv .venv
.venv/Scripts/python.exe -m pip install --upgrade pip
.venv/Scripts/python.exe -m pip install -e ".[dev]"
.venv/Scripts/python.exe -m pytest -q
```

All tests must pass (112 at the time of writing). If any fail, stop and report the output to
the owner; do not "fix" tests to make them pass.

## Step 3 — Backfill historical data (long; run in the background)

Run these in order. Each is resumable; rerun after a 307 failure. Report progress to the owner
every so often (e.g. after each command), not after every log line.

```bash
.venv/Scripts/twtm.exe -v prices backfill
.venv/Scripts/twtm.exe -v futures backfill
.venv/Scripts/twtm.exe -v futures backfill --dataset daily --product TX --start 2005-01-01
.venv/Scripts/twtm.exe -v stocks backfill --start 2025-09-15
```

Expected durations on a home connection: prices 30-90 min (2005 onward, TWSE is slow),
futures a few minutes, TX history ~15 min, all stocks 30-60 min (about 300 trading days ×
listed + OTC). `stocks backfill` prints `抓取 … 中止：TWSE…` if TWSE blocked it; wait and rerun.
It also loads company info (industry, capital) at the end.

Then check data quality:

```bash
.venv/Scripts/twtm.exe prices check
```

Every line should start with `OK`. A line `缺成交值：<today>` alone is fine (turnover is
published later in the day). Anything else NG: rerun the relevant backfill once; if still NG,
report it.

## Step 4 — Build and preview the site locally

```bash
.venv/Scripts/twtm.exe -v site build
.venv/Scripts/python.exe -m http.server 8000 --directory site
```

The build prints a summary like `{'indices': 6, 'stocks': ~2300, ... 'environment': ...}`.
`indices` must be 6 and `stocks` should be over 2,000. Tell the owner to open
http://localhost:8000/app/ in their browser (the root is the public 台股一週大事) and check: 市場總覽 shows six index cards with charts;
個股查詢 finds `2330`; entering a buy price shows stop levels. Stop the server (Ctrl+C) after
they confirm.

## Step 5 — Cloudflare Pages (needs the owner)

1. **Owner action:** create a free Cloudflare account at https://dash.cloudflare.com/sign-up
   (they may already have one; they log in with Gmail). In the dashboard, if Cloudflare offers
   "Connect to Git", tell them **not** to — this project uses direct upload, and a Git-connected
   Pages project cannot be switched to direct upload later.
2. Log in wrangler. This opens a browser; **the owner clicks "Allow"**:

   ```bash
   npx --yes wrangler@3 login
   npx --yes wrangler@3 whoami
   ```

3. Create the Pages project:

   ```bash
   npx --yes wrangler@3 pages project create tw-trend-monitor --production-branch main
   ```

   If the name is taken, pick another (e.g. `tw-trend-monitor-<something>`) and update
   `--project-name` in **both** `scripts/deploy.bat` and `scripts/update.bat`. That file change
   is local only; tell the owner, and do not commit it unless they ask.

4. First deploy:

   ```bash
   npx --yes wrangler@3 pages deploy site --project-name tw-trend-monitor --branch main --commit-dirty=true
   ```

   The output ends with the site URL (`https://tw-trend-monitor.pages.dev` or similar). The root is the
   public 「台股一週大事」; the private site is at `/app/`. Give both URLs to the owner.

## Step 6 — Make the site private (owner does this in the browser)

The private site (`/app/`) contains per-stock stop-loss tools and must not be public. The root, `/calendar/`
and `/market/` are public by design (see `docs/public-site.md`). Walk the owner through
this in Traditional Chinese, one item at a time, and wait for confirmation:

1. Cloudflare dashboard → **Zero Trust** (first time: choose the **Free** plan; a team name is
   requested — any name is fine; a payment method may be asked for verification but the free
   plan is $0 for up to 50 users).
2. **Access → Applications → Add an application → Self-hosted**.
3. Create two applications, both with domain `tw-trend-monitor.pages.dev` (use the actual project name if it differs):
   `private-app` with an empty subdomain and six paths (`app`, `app/*`, `app*`, `data`, `data/*`, `data*`), and one for
   preview URLs with subdomain `*` and an empty path. See `docs/public-site.md` for why each entry is needed.
4. Add the same policy to both: Action **Allow**, Include → **Emails** → the owner's Gmail address.
5. Keep the default login method **One-time PIN**. Save.

Then ask the owner to open `/app/` in a private/incognito window: it must ask for an email
and send a code. If it opens without asking, Access is not applied — recheck the domain and path.

The Cloudflare UI changes from time to time. If the labels differ, use the current Cloudflare
docs for "Cloudflare Access self-hosted application" rather than guessing.

## Step 7 — Desktop shortcut for manual updates

The owner updates manually (no scheduled task). Create a desktop shortcut to
`scripts\update.bat`, which runs `twtm daily` (futures → prices → all stocks → signals →
forward log → site build) and then deploys, showing progress and pausing at the end.

PowerShell (works for OneDrive-redirected desktops too):

```powershell
$repo = (Resolve-Path .).Path
$desktop = [Environment]::GetFolderPath('Desktop')
$s = (New-Object -ComObject WScript.Shell).CreateShortcut("$desktop\更新台股網站.lnk")
$s.TargetPath = "$repo\scripts\update.bat"
$s.WorkingDirectory = $repo
$s.Save()
```

Ask the owner to double-click it once to confirm it runs through to `Done.` (5-10 minutes),
then refresh the site on their phone.

## Step 8 — Wrap-up report to the owner

Summarise in Traditional Chinese:
- site URL, and that it asks for email login;
- data coverage (`twtm prices check` results; first and last stock trading dates);
- how to update (double-click the desktop shortcut after 15:00 on trading days);
- anything that failed or was skipped.

## Step 9 — Business cycle signal (景氣對策信號) data

The cloud session could not reach the NDC site (HTTP 403), so the 長線參考 page shows
"尚未取得" until data exists locally. On the owner's PC:

1. Try to fetch NDC 景氣指標 monthly data (景氣對策信號綜合分數, 領先指標綜合指數,
   領先指標不含趨勢指數) from the official NDC open data / 景氣指標查詢系統. If a stable
   machine-readable URL works, implement `twtm macro update-ndc` in `src/twtm/ingest/macro.py`
   writing rows to `macro_monthly` with series `ndc_signal_score`, `ndc_leading_index`,
   `ndc_leading_notrend` (month `YYYY-MM`, source `ndc`), add an offline test with a recorded
   fixture, and add it to `twtm daily` (failure must not stop the rest of the update).
2. If automatic fetching is not possible, ask the owner to download the CSV in the browser and run
   `twtm macro import-ndc <file.csv>` (Big5/UTF-8 and 民國 dates are handled).
3. Rebuild and deploy (`scripts\update.bat`) and confirm the light shows on the 長線參考 tab.

## Troubleshooting

| Symptom | Action |
|---|---|
| `HTTP 307` from twse.com.tw, "重試 6 次仍失敗" | TWSE rate limit. Wait 3-5 min, rerun the same command. |
| `UnicodeEncodeError` | `PYTHONUTF8=1` not set for that command. |
| `database is locked` | Another twtm process is running; wait for it or stop it. Only one writer at a time. |
| `site build` gives `stocks: 0` | Run `stocks backfill` first; check `data/twtm.db` exists. |
| wrangler: not logged in / 10000 auth errors | `npx --yes wrangler@3 login` again; owner must click Allow. |
| Site shows old data on phone | Browser cache: pull to refresh. Check the date at top right. |
