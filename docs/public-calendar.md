# 公開頁：財經行事曆（/calendar/）與市場數據（/market/）

網站其他頁面仍只有擁有者可見（Cloudflare Access）。只有 `/calendar/`、`/market/`、`/robots.txt`、`/sitemap.xml` 對外公開。

## 檔案

| 檔案 | 說明 |
|---|---|
| `web/calendar/events.json` | 事件資料，人工維護，只收官方來源的日期 |
| `web/calendar/calendar.css`、`calendar.js` | 公開頁專用的樣式與互動（不引用私人頁面的任何檔案） |
| `src/twtm/site/calendar.py` | 產生 `site/calendar/index.html`（本月）、`site/calendar/YYYY-MM/`（每月一頁）、`site/robots.txt`、`site/sitemap.xml` |
| `tests/test_calendar.py` | 資料驗證、夏令時間換算、公開頁不引用私人資源 |

`twtm site build`（每日更新已包含）會一併產生；只想重建行事曆可用 `twtm site calendar`。
公開網址預設 `https://tw-trend-monitor.pages.dev`，換網域時設定環境變數 `TWTM_SITE_URL`（影響 canonical 與 sitemap）。

## 一次性設定：讓 /calendar/ 不需登入（在 Cloudflare 操作）

現有的 Access 應用程式保護整個網域，所以要另外建一個**只涵蓋公開路徑**、動作為 **Bypass** 的應用程式。
Access 以路徑較具體的應用程式優先。

1. Cloudflare Zero Trust → Access → Applications → Add an application → Self-hosted。
2. 名稱例如 `tw-trend-monitor public calendar`。
3. Application domain（同一個應用程式加入多筆）：
   - `tw-trend-monitor.pages.dev`，path `calendar`
   - `tw-trend-monitor.pages.dev`，path `calendar/*`
   - `tw-trend-monitor.pages.dev`，path `market`
   - `tw-trend-monitor.pages.dev`，path `market/*`
   - `tw-trend-monitor.pages.dev`，path `robots.txt`
   - `tw-trend-monitor.pages.dev`，path `sitemap.xml`
4. Policy：Action 選 **Bypass**，Include 選 **Everyone**。
5. 不要對 `*.tw-trend-monitor.pages.dev`（預覽網域）加 Bypass；預覽網址維持鎖住。

上線前用無痕視窗檢查（PowerShell `Invoke-WebRequest` 也可以）：

- `https://tw-trend-monitor.pages.dev/calendar/`、`/market/`、`/market/inst/` → 不用登入直接看到。
- `https://tw-trend-monitor.pages.dev/`、`/data/market.json`、`/app.js` → 都被導到 `*.cloudflareaccess.com` 登入頁。
- `https://tw-trend-monitor.pages.dev/robots.txt`、`/sitemap.xml` → 看得到，而且只列 `/calendar/` 與 `/market/`。

做完把結果記到 `docs/local-setup-status.md`。

## 市場數據公開頁（/market/、/market/inst/）

`twtm site build` 產生私人資料後，由 `src/twtm/site/public_market.py` 從中**白名單挑出**官方事實數據，
寫成 `site/market/data.json`，頁面只讀這個檔案：

- 市場總覽：加權指數、櫃買指數（近 120 日 K 線、20／60 日均線、漲跌幅）、上市櫃個股站上均線比例、
  融資餘額、融資維持率（本站估算）、借券賣出、融券、Put/Call 比、大額交易人與外資台指期部位。
- 法人買賣：外資、投信近 5／10／20 日買賣超排行與同步買賣超（不可點進個股分析）。

刻意不放：短中長線多空、市場環境、價格轉弱、SAR、強勢股、產業強弱分類、長線估值、美股指數
（Yahoo 來源）。要新增欄位時先確認是官方公開的事實數據、不含買賣判斷，再加進白名單與測試
（`tests/test_public_market.py`）。圖表函式庫 Lightweight Charts（Apache-2.0）複製到 `/market/` 並附授權檔與頁尾標示。

## 隔離原則

- 公開頁只載入 `/calendar/`、`/market/` 底下自己的檔案，沒有 `/data/`、`app.js`、`style.css`、圖表函式庫或任何金鑰；測試會檢查。
- 私人首頁已有 `<meta name="robots" content="noindex, nofollow">`。
- `robots.txt` 只寫 `Allow: /calendar/`、`Allow: /market/` 與 `Disallow: /`，不列任何私人路徑；sitemap 只有行事曆頁。

## 資料維護

事件格式見 `events.json`（`timeLocal`＋`timeZone` 存原始時區時間，建置時換算台北時間，不要直接存台北時間）。

- **每年 12 月**：匯入隔年 FOMC（Federal Reserve FOMC calendar）、台灣央行理監事會（央行新聞稿「○年理監事聯席會議預定日期」）、
  台股休市日（證交所市場開休市日期）、台指期結算日。
- **每月月初**：確認下個月的 BLS（CPI、就業報告）日期；台積電每季法說會公告後（通常前一個月）從公開資訊觀測站補上；把已由官方確認的 `tentative` 改成 `confirmed`。
- **官方臨時改期**：直接改 `events.json` 再重建。

目前資料（2026-12-26 整理）：

| 類別 | 範圍 | 來源 | 狀態 |
|---|---|---|---|
| FOMC | 2026/12～2027/11 | federalreserve.gov FOMC calendar | confirmed |
| 美國 CPI、非農 | 2026/12～2027/12 發布 | bls.gov release schedule | confirmed |
| 台灣央行理監事會 | 2026/12、2027 全年 | 央行 115/12/17 新聞稿 | confirmed |
| 台股休市、封關、開盤 | 2026/12/25、2027 全年 | 證交所 116 年市場開休市日期 | confirmed |
| 台指期結算 | 2026/12～2027/12 | 依期交所規則（第三個星期三，遇休市順延）推算 | **tentative**：期交所網站擋自動讀取，請人工到期交所網站核對後改為 confirmed |
| 月營收公告期限 | 每月 10 日 | 證券交易法第 36 條 | confirmed |
| 美國 PCE、GDP | 2026/12～2027/12 | bea.gov release schedule（`/news/schedule/next-year`） | confirmed |
| 歐洲央行、日本央行 | 2027 全年（決策日，只標日期） | ecb.europa.eu、boj.or.jp 會議日程 | confirmed |
| 台灣 CPI、GDP 概估、出口、外銷訂單 | 2026/12～2027/12 | 主計總處「預告統計資料發布時間表」（含財政部、經濟部項目） | confirmed |
| 台積電法說會 | 2027/1/14 14:00 | 公開資訊觀測站法人說明會（t100sb02_1，co_id=2330） | confirmed；每季公告後再補下一次 |

尚未做：MSCI 季度調整（msci.com 擋自動讀取，需人工抄官方日期）、台積電 2027 年第 2 次以後的法說會（尚未公告），以及 Phase 2 的 `.ics` 訂閱與年度 SEO 頁。

只收台積電一家公司的法說會；不加其他個股。
