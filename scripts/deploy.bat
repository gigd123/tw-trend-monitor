@echo off
REM Deploy the generated site/ folder to Cloudflare Pages (requires Node.js and a one-time "npx wrangler login").
cd /d "%~dp0.."
if not exist site\index.html (
  echo site\index.html not found. Run: twtm site build
  exit /b 1
)
if not exist data mkdir data
echo ===== %date% %time% ===== >> data\deploy.log
call npx --yes wrangler@3 pages deploy site --project-name tw-trend-monitor --branch main --commit-dirty=true >> data\deploy.log 2>&1
