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

## Cloudflare Access 設定（兩個應用程式，2026-12-26 起）

兩個都是 Self-hosted，Policy 相同：Action **Allow**、Include **Emails**，只有擁有者的 email。
Domain 都選 `tw-trend-monitor.pages.dev`：

| 應用程式 | Subdomain | Path | 用途 |
|---|---|---|---|
| `private-app` | 空白 | `app`、`app/*`、`app*`、`data`、`data/*`、`data*`（共六筆） | 鎖正式網址的私人網站與舊資料路徑 |
| 原本的應用程式 | `*` | 空白 | 鎖所有預覽網址 |

- **預覽網址那筆不能刪、也不能加 path**：每次部署都會留下一個預覽網址，舊的預覽網址根目錄還有私人資料。
- `app*`、`data*` 用來擋 `/app%2Fdata/market.json` 這類把 `/` 編碼的寫法；只有 `app`、`app/*` 時擋不到。
- 鎖 `data` 是因為新版部署後，正式網址的 `/data/market.json` 仍讀得到舊的私人資料（原因未確認，可能是快取）。
- 因此公開頁的路徑**不可以用 `app` 或 `data` 開頭**，否則會被鎖住。
- 平常執行 `scripts\update.bat` 不需要動 Access。

### 從整站上鎖改成現在的設定（順序很重要）

原則：先加新鎖並確認生效，最後才拿掉整站的鎖。不要直接修改或刪除正在保護整站的那一筆。

1. 先部署新版（`scripts\update.bat`），登入後確認 `/app/` 正常。
2. 新增 `private-app`（上表六筆），原本的應用程式先不動。
3. 確認 `/app/`、`/data/market.json` 已由 `private-app` 接手：登入轉址網址的 `kid` 參數會和首頁的不同。
4. 從原本的應用程式刪掉 Subdomain、Path 都空白的那筆，只留 `*`。
5. 立刻檢查（不帶登入狀態）：
   - `/`、`/calendar/`、`/market/`、`/market/inst/`、`/market/taiex/`、`/robots.txt`、`/sitemap.xml` → 直接看到。
   - `/app/`、`/app/data/market.json`、`/app/app.js`、`/app%2Fdata/market.json`、`/data/market.json` → 302 到
     `*.cloudflareaccess.com`。
   - 所有預覽網址（`wrangler pages deployment list` 可列出）的 `/`、`/data/market.json`、`/app/data/market.json` → 也要登入。
6. 有任何一項不對，先把 Subdomain、Path 都空白的那筆加回原本的應用程式，整站重新上鎖，再查原因。

目前沒有 404 頁，不存在的網址會回應 200 並顯示首頁；檢查時要看內容，不能只看狀態碼。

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

- 私人檔案一律放在 `/app/` 底下；正式網址的 Access 保護 `app`、`data` 開頭的路徑（見上）。新增私人功能時不要把檔案放到根目錄。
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
