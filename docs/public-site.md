# 公開網站「台股一週大事」與私人網站（/app/）

網站根目錄對外公開，名稱是「台股一週大事」；私人網站（個股分析、強勢股、長線參考等）全部搬到 `/app/`，
只有擁有者登入後可看。

| 路徑 | 內容 | 誰能看 |
|---|---|---|
| `/` | 首頁：本週重大財經事件（可切換上一週／下一週、改看月曆） | 公開 |
| `/calendar/`、`/calendar/YYYY-MM/` | 月曆 | 公開 |
| `/market/`、`/market/inst/` | 大盤與籌碼數據、外資投信買賣超排行 | 公開 |
| `/market/taiex/`、`/market/tpex/` | 加權、櫃買指數詳細頁（近一年 K 線、均線、成交量、關鍵價位、近 20 日行情） | 公開 |
| `/robots.txt`、`/sitemap.xml` | 搜尋引擎用 | 公開 |
| `/app/`（含 `/app/data/`） | 私人網站 | **只有擁有者**（Cloudflare Access） |

## 檔案

| 檔案 | 說明 |
|---|---|
| `web/app/` | 私人網站前端（`index.html`、`app.js`、`style.css`、`vendor/`）→ 輸出到 `site/app/` |
| `web/calendar/events.json` | 事件資料，人工維護，只收官方來源的日期 |
| `web/calendar/calendar.css`、`calendar.js` | 首頁與月曆的樣式、互動（不引用私人頁面的任何檔案） |
| `src/twtm/site/calendar.py` | 產生首頁 `site/index.html`（週檢視）、`site/calendar/`（月曆）、`site/calendar/week.json` |
| `src/twtm/site/public_market.py` | 產生 `site/market/` |
| `src/twtm/site/public.py` | 公開頁導覽列、`robots.txt`、`sitemap.xml` |
| `src/twtm/site/export.py` | 整個網站的建置；開始前會刪掉舊版留在根目錄的私人檔案（`data/`、`app.js` 等） |
| `tests/test_calendar.py`、`tests/test_public_market.py` | 資料驗證、夏令時間換算、週檢視、公開頁不引用私人資源 |

`twtm site build`（每日更新已包含）會一併產生全部頁面；只想重建行事曆可用 `twtm site calendar`。
公開網址預設 `https://tw-trend-monitor.pages.dev`，換網域時設定環境變數 `TWTM_SITE_URL`（影響 canonical 與 sitemap）。

首頁預設是週檢視；使用者按「月」之後，瀏覽器會記住（localStorage `cal.view`），下次打開首頁直接跳到月曆，按「週」改回來。
首頁的「本週」由瀏覽器依台北時間計算，所以幾天沒有重新部署，首頁仍會顯示正確的這一週；
搜尋引擎看到的是建置當下那一週。

## 一次性設定：Cloudflare Access 改成只保護 /app/（順序很重要）

以前的設定是「整個網域上鎖」。現在根目錄要公開，改成「只鎖 `/app/`」。
**一定要先部署新版，再改 Access**：舊版的私人資料放在根目錄（`/data/`），如果先改 Access，舊資料會短暫公開。

1. 在電腦上跑 `scripts\update.bat`（或 `twtm site build` 後 `scripts\deploy.bat`），部署新版。
   這時 Access 還鎖著整個網域，所以什麼都不會外露。登入後確認 `https://tw-trend-monitor.pages.dev/app/` 正常。
2. Cloudflare Zero Trust → Access → Applications → 編輯原本保護網站的應用程式 → Application domain：
   - 把 `tw-trend-monitor.pages.dev` 那一筆的 path 改成 `app`；
   - 再新增一筆 `tw-trend-monitor.pages.dev`，path `app/*`；
   - **`*.tw-trend-monitor.pages.dev`（預覽網址）那一筆不要動，path 保持空白**。每次部署都會留下一個預覽網址，
     舊的預覽網址裡還有放在根目錄的舊私人資料，必須維持整個鎖住。
   - Policy 不變（只允許自己的 email）。
3. 如果之前為 `/calendar/`、`/market/` 建過 Bypass 應用程式，可以刪掉（留著也沒關係）。
4. 用無痕視窗檢查（PowerShell `Invoke-WebRequest` 也可以）：
   - `/`、`/calendar/`、`/market/`、`/market/inst/`、`/robots.txt`、`/sitemap.xml` → 不用登入直接看到。
   - `/app/`、`/app/data/market.json`、`/app/app.js` → 被導到 `*.cloudflareaccess.com` 登入頁。
   - `/data/market.json`、`/app.js` → 404（舊位置已經沒有檔案）。
   - 任何一個預覽網址（`https://<一串字>.tw-trend-monitor.pages.dev/`）→ 仍然要登入。
5. 把瀏覽器書籤、手機主畫面捷徑改成 `https://tw-trend-monitor.pages.dev/app/`。

做完把結果記到 `docs/local-setup-status.md`。

## 市場數據公開頁（/market/、/market/inst/）

`twtm site build` 產生私人資料後，由 `src/twtm/site/public_market.py` 從中**白名單挑出**官方事實數據，
寫成 `site/market/data.json`，頁面只讀這個檔案：

- 市場總覽：加權指數、櫃買指數（近 120 日 K 線、20／60 日均線、漲跌幅）、上市櫃個股站上均線比例、
  融資餘額、融資維持率（本站估算）、借券賣出、融券、Put/Call 比、大額交易人與外資台指期部位。
- 指數詳細頁：總覽的指數卡片點進去；近一年 K 線（可切 1／3／6 個月、1 年）、10／20／60 日均線、成交量、
  關鍵價位（均線、近期高低點與收盤差距）、近 20 個交易日行情。不放多空判斷、轉弱程度、SAR、訊號研究。
- 法人買賣：外資、投信近 5／10／20 日買賣超排行與同步買賣超（不可點進個股分析）。

刻意不放：短中長線多空、市場環境、價格轉弱、SAR、強勢股、產業強弱分類、長線估值、美股指數
（Yahoo 來源）。要新增欄位時先確認是官方公開的事實數據、不含買賣判斷，再加進白名單與測試
（`tests/test_public_market.py`）。圖表函式庫 Lightweight Charts（Apache-2.0）複製到 `/market/` 並附授權檔與頁尾標示。

## 隔離原則

- 私人檔案一律放在 `/app/` 底下；Access 只需要保護這一個路徑。新增私人功能時不要把檔案放到根目錄。
- 公開頁只載入 `/calendar/`、`/market/` 底下自己的檔案，不引用 `/app/` 的任何東西，也沒有金鑰；測試會檢查。
- 私人網站 `/app/index.html` 帶 `<meta name="robots" content="noindex, nofollow">`。
- `robots.txt` 只有 `Allow: /` 與 sitemap，不列任何私人路徑；sitemap 只列公開頁。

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
