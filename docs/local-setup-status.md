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
