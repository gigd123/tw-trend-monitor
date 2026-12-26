# 本機安裝進度紀錄

依 `docs/claude-local-setup.md` 在擁有者的 Windows 電腦上安裝，2026-12-06 ～ 2026-12-07。

| 步驟 | 狀態 | 備註 |
|---|---|---|
| 0. 環境需求 | ✅ | 原本沒有 Python，用 winget 安裝 Python 3.12.10；Node.js 20.15.1、Git 2.45.2 已有 |
| 1. 取得程式碼 | ✅ | 分支 `claude/magical-meitner-8v4jjr` |
| 2. Python 環境與測試 | ✅ | 112 passed |
| 3. 回補歷史資料 | ✅ | 全程沒有遇到 HTTP 307，約 2.5 小時 |
| 4. 本機預覽 | ✅ | 擁有者確認：市場總覽、個股查詢 2330、停損價位都正常 |
| 5. Cloudflare Pages | ✅ | 專案名 `tw-trend-monitor`（沒有撞名，scripts 不用改），已部署正式版 |
| 6. 網站設為私人 | ✅ | Access self-hosted 應用程式涵蓋主網域與 `*.` 預覽網域；無痕視窗測試會要求 email 驗證碼 |
| 7. 桌面捷徑 | ⏳ | 「更新台股網站」已建立，擁有者尚未雙擊測試到 `Done.` |

## 資料涵蓋範圍（`twtm prices check` 全部 OK）

- TAIEX、TAIEX_TR、TPEX、2330：2005-01-03 ～ 2026-12-04，5,389 日
- ^DJI、^GSPC、^IXIC、^SOX：2005-01-03 ～ 2026-12-04，5,516 日
- 全部個股：2025-09-15 ～ 2026-12-04，寫入 678,620 筆；公司基本資料 1,998 筆
- `site build`：indices 6、stocks 2,329、資料日期 2026-12-04
- 大小：`data/` 139 MB，`site/` 24 MB

## 安裝時遇到的狀況

- 第一次在 Zero Trust 新增 Access 應用程式時沒有存成功，清單裡沒有出現，網站沒有被鎖住。重新建立並確認出現在清單後才生效。之後要驗證，請實際打開網站，確認會被導到 `*.cloudflareaccess.com`。
- 為了在正式內容上線前確認 Access 鎖有效，先部署了一個只有「網站準備中」字樣的測試頁。
- Zero Trust 第一次進入時，會先導到 get-started 頁面，要先完成 team name 和 Free 方案設定，才能新增應用程式。
- 這台電腦的 Git Bash `curl` 會回傳 error 43，改用 PowerShell `Invoke-WebRequest` 測試。

## 2026-12-14 十二月功能更新（依 `docs/claude-local-update-2026-12.md`）

- pull 到 `4a597c7`，`pip install -e ".[dev]"`，164 passed。
- `scripts\update.bat` 一次跑完（約 1 小時），全程沒有 HTTP 307，部署成功。
  - 個股法人：寫入 13,245 筆（略過已有的 108 段）；`inst_stock` 2026-09-11 ～ 2026-12-14
  - 大盤本益比：只需更新 2 筆；`market_valuation` 2010-01-29 ～ 2026-12-14，205 筆
  - 大盤籌碼：抓取 314 段、寫入 272,381 筆；`margin_market` 2026-06-22 ～ 2026-12-14，
    `opt_pcr` 與 `fut_large_trader` 2023-12-15 ～ 2026-12-14
  - `site build`：indices 6、stocks 2,330、資料日期 2026-12-14
- `twtm prices check` 全部 OK：台股到 2026-12-14，美股到 2026-12-11。
- 尚待：擁有者在網站上確認新頁面（大盤籌碼、法人買賣、SAR、本益比河流圖）；景氣燈號仍未匯入。

## 2026-12-26 公開首頁上線、私人網站移到 `/app/`（依 `docs/public-site.md`）

- pull 到 `d0c8a3b`，`scripts\update.bat` 部署成功。這次沒有跑測試。
- Access 改成兩個應用程式：`private-app` 鎖 `/app`、`/data` 開頭的路徑，原本的應用程式只留 `*` 鎖預覽網址。
- 最後檢查（不帶登入狀態）：10 個公開網址可直接開；25 個私人路徑（含編碼、大小寫、`../` 寫法）、
  21 個預覽網址與 `main`（各 3 個路徑）都會導到登入頁。
- 過程中的狀況：
  - 第一次修改 Access 後，正式網址與所有預覽網址都變成不用登入，私人頁面與市場資料曾短暫公開。原因未確認。
    改回整站上鎖並確認後，才改用「先加新鎖、最後拿掉整站鎖」的做法。
  - 儲存 `private-app` 的 `app*`、`data*` 時出現 `access.api.error.conflict: destination belongs to another application`，
    但從外部檢查兩筆都已生效。原因未確認。
  - Git Bash `curl` 平行測試時又出現 error 43，改用 Python 檢查。
- 擁有者已登入確認 `/app/` 內容正常。尚待：更新書籤。

## 2026-12-26 Google Search Console（公開頁）

- 資源類型是「網址前置字元」`https://tw-trend-monitor.pages.dev/`，用 HTML 標記驗證。標籤在 `src/twtm/site/calendar.py`
  的 `GOOGLE_SITE_VERIFICATION`（`0c53bfa` 已部署），驗證後也要保留。
- `sitemap.xml` 已提交，當天狀態為「無法擷取」、類型「未知」。
- 「要求建立索引」當天超過單日配額，尚未送出 `/` 與 `/market/`。
- 尚待：隔天再要求建立索引；約三天後（2026-12-29）再看 sitemap 狀態。
- 網域與廣告：先用免費網址試一兩個月，看自己、親友與搜尋曝光的情況，再決定要不要買網域；AdSense 之後再說。
