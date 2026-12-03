@echo off
REM Manual update: double-click to fetch data, rebuild the site and deploy. Shows progress in this window.
cd /d "%~dp0.."
set PYTHONUTF8=1
set PYTHONIOENCODING=utf-8
chcp 65001 >nul
call .venv\Scripts\activate.bat
if not exist data mkdir data
echo ===== %date% %time% ===== >> data\daily.log
echo [1/2] Updating data and building site (5-10 minutes)...
twtm daily
if errorlevel 1 echo Some steps failed. The site was still built from the data available.
echo.
echo [2/2] Deploying to Cloudflare Pages...
call npx --yes wrangler@3 pages deploy site --project-name tw-trend-monitor --branch main --commit-dirty=true
if errorlevel 1 (echo Deploy failed. Check that "npx wrangler whoami" shows you are logged in.) else (echo Done.)
echo.
pause
