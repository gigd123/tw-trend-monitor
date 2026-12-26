# tw-trend-monitor

個人使用的台股多空趨勢與資金風險監控系統。透過短、中、長線市場指標，辨識台股趨勢轉弱的早期訊號，協助管理持股水位。

目前階段：**個人網站 v1**（市場總覽、個股查詢與停損停利試算、產業強弱）。上線步驟見 [docs/deploy.md](docs/deploy.md)。

## 網站

在家裡電腦產生、部署到 Cloudflare Pages 的靜態網站（個人測試用，請用 Cloudflare Access 鎖起來）。想更新時雙擊 `scripts\update.bat`：

- **市場總覽**：S&P 500、Nasdaq、費半、道瓊、加權、櫃買的短中長線多空與判斷原因、近 3 個月 K 線；
  依「主流動能波段」策略第一階段判斷市場環境（積極做多／選擇性做多／防禦模式）。
  下方「大盤籌碼」：融資餘額（上市＋上櫃）與融資維持率估算（個股融資張數 × 收盤 ÷ 融資金額）、
  借券賣出餘額市值與融券張數、選擇權 Put/Call 比（未平倉、成交量）、台指期前五／前十大交易人與
  前十大特定法人淨部位（對照外資台指期）。皆為參考、尚未回測，不參與市場環境判斷。
- **個股查詢**：輸入代號或名稱 → 短中長線、價格轉弱程度、策略檢查清單、進場型態；
  輸入買進價 → 原始停損、移動停損、停利參考、部位試算（依單筆風險計算，並受單檔上限限制，預設 10%）。
  圖上與文字顯示 SAR（拋物線轉向指標，AF 0.02／+0.02／上限 0.2）多空與明日 SAR 價位，僅供參考、尚未回測，
  不影響短中長線判斷與市場環境。強勢股、投信常買表會標出同產業集中（≥ 3 檔）。
- **強勢股**：短中長線皆偏多、且所屬產業為「主流候選」的個股，依 60/20 日漲幅與趨勢分數排名前 10
  （不足 10 檔時以「接近」條件遞補並標示）。這是篩選結果，不是買進建議，也未經回測。
  另列「投信近 20 日常買」：近 20 個交易日投信買超 ≥ 10 天且累計買超的個股。
  規模依市值排名（前 50 大型、51～150 中型、其餘小型）。
  個股法人資料：`twtm stocks inst`（`twtm daily` 已包含；第一次自動回補約 60 個交易日）。
- **法人買賣**：外資、投信在一週（5 日）、10 日、一個月（20 日）的買超／賣超前 20 名
  （金額＝每日買賣超股數 × 當日收盤，只含普通股），附買賣超天數、占成交量、區間漲跌與產業集中提醒。
- **產業強弱**：官方產業分類的強弱排名。
- **長線參考**（另類指標）：
  - 波浪理論位置：自動找出週線轉折點，但「浪的編號」是人工判讀，寫在
    `src/twtm/site/wave_count.toml`（含判讀日期 `as_of`）。程式只依收盤價自動判斷哪個情境成立；
    判讀日期之後出現新的大轉折時，頁面會提示「判讀可能過期」，需要人工更新 toml。
  - 本益比河流圖：大盤本益比（上市公司 總市值 ÷ 總盈餘，證交所個股本益比計算）與 10～30 倍河流線，
    2010 年起每月一點。`twtm valuation update`（`twtm daily` 已包含；第一次約 40 分鐘，可中斷續跑）。
  - 景氣對策信號（國發會）：資料存在 `macro_monthly` 表。可從國發會下載 CSV 後執行
    `twtm macro import-ndc 檔案.csv` 匯入；沒有資料時頁面會顯示說明。

```bash
twtm stocks backfill --start 2025-09-15   # 首次：全部上市櫃個股約 14 個月
twtm site build                           # 產生 site/
python -m http.server 8000 --directory site
```

規則對照與限制：[docs/strategy-momentum-swing.md](docs/strategy-momentum-swing.md)。個股進出場規則**尚未回測驗證**。

## 網站結構：公開的「台股一週大事」＋私人的 /app/

- `/`：**台股一週大事**（公開）。預設顯示本週重大財經事件，可切換上一週／下一週或改看月曆（`/calendar/`）。
  事件涵蓋 FOMC、美國 CPI／非農／PCE／GDP、歐洲與日本央行、台灣央行理監事會、台灣 CPI／GDP／出口／外銷訂單、
  台指期結算、台股休市、月營收公告期限與台積電法說會，全部換算成台北時間並附官方來源；資料在
  `web/calendar/events.json` 人工維護。
- `/market/`、`/market/inst/`：大盤與籌碼數據、外資投信買賣超排行（公開版，只含官方事實數據、不含多空判斷）。
- `/app/`：私人網站（本 README 其他段落說的「網站」），由 Cloudflare Access 保護。

`twtm site build` 一次產生全部頁面。結構、Cloudflare Access 設定（只鎖 `/app/`，以及必須先部署再改設定的順序）
與維護流程見 [docs/public-site.md](docs/public-site.md)。

## 文件

- [docs/ideas/333-growth-screen.md](docs/ideas/333-growth-screen.md)：分析師「333 成長選股法」評估（構想，尚未實作）
- [docs/mvp-spec-v1.2.md](docs/mvp-spec-v1.2.md)：**目前的 MVP 開發規格**（短線風險預警定位、Phase 劃分、訊號定義、減碼回測、資料表）
- [docs/spec-v1.1-changes.md](docs/spec-v1.1-changes.md)：規格 v1.1 修訂（轉空事件定義、計分架構、百分位門檻、Phase 1 範圍）
- [docs/data-feasibility.md](docs/data-feasibility.md)：逐項資料來源實測結果與最低成本資料架構

## 安裝

```bash
pip install -e ".[dev]"
```

Windows 也可以執行（已加入 `tzdata` 依賴，提供 Windows 缺少的時區資料）。

資料庫預設在 `data/twtm.db`，可用環境變數 `TWTM_DB` 或 `--db` 指定。

## 價格資料

標的：加權指數、櫃買指數、台積電（2005 起），以及費半、Nasdaq（國際同步條件用）。台積電另抓除權息資料，計算還原價並標記除權息日。

```bash
twtm prices backfill             # 首次：回補 2005 至今（證交所限速，約 1～2 小時，可中斷續跑）
twtm prices update               # 每日：重抓最近 35 天
twtm prices check                # 品質檢查：缺交易日、缺 OHLC、高低價矛盾、異常變動
```

## 訊號研究（Phase 2）

三個訊號系列（定義見 [mvp-spec-v1.2 §4、§4A、§4B](docs/mvp-spec-v1.2.md)）：

| 系列 | 版本 | 內容 |
|---|---|---|
| `gap` | gap-v2 | 高檔跳空向下 |
| `ma` | ma-v1 | 跌破均線、均線死叉、20 日線下彎、連續收低 |
| `breakout` | fb-v1 | 假突破、二次創高假突破、假突破後跳空 |

參數在 `src/twtm/signals/default.toml`；改參數要升級該系列的 `version`，舊版設定另存凍結（如 `gap-v1.toml`）。

```bash
twtm research run --family ma    # 研究報告 → reports/<版本>/<標的>.md（gap | ma | breakout）
twtm research run --family gap --config src/twtm/signals/gap-v1.toml   # 重現舊版
twtm signals compute             # 計算所有系列的訊號，寫入 signal_event
twtm signals recent --days 30    # 最近的訊號
```

研究以「訊號後 20 日內回檔 ≥ 4 ATR 的機率」判定（research-v2）：訊號是警訊，不是預測下跌。
每個變體分探索期（2005–2018）與驗證期（2019–）比較，判定規則在看結果前固定。

## 價格風險分數與減碼回測

價格趨勢轉弱程度（pw-v1）：由「跌破 20 日線後站不回」「5 日線在 20 日線之下」「20 日線下彎」三個狀態合成，
分為正常、初步轉弱、明顯轉弱、趨勢惡化。

```bash
twtm risk show --days 15         # 最近的轉弱程度
twtm backtest run --symbol TAIEX --symbol TPEX   # 目前 bt-v2：9 組參數 × 2 成本情境 × 1,000 次隨機警報 → reports/bt-v2/
twtm backtest run --config src/twtm/signals/bt-v1.toml   # 重現 bt-v1
twtm backtest hedge              # 期貨避險 hedge-v1 → reports/hedge-v1/（需要台指期 2005 起行情與加權報酬指數）
```

參數在 `src/twtm/signals/default.toml` 的 `[risk]`、`[backtest]`、`[hedge]`。

期貨避險回測需要的資料：

```bash
twtm futures backfill --dataset daily --product TX --start 2005-01-01
```

```bash
twtm prices backfill --only twse.total_return.TAIEX_TR --only finmind.total_return.TAIEX_TR
```

## 期貨籌碼

商品：臺股期貨（TX）、小型臺指（MTX）、微型臺指（TMF）。

```bash
twtm futures backfill            # 首次：回補期交所 3 年視窗（約 5 分鐘，可中斷續跑）
twtm futures update              # 每日：重抓最近 10 天（台灣時間 15:00 後執行可取得當日資料）
twtm futures show --days 20      # 外資淨未平倉、非法人多空比（估算）
twtm futures status              # 各來源資料涵蓋範圍
```

期交所只保留最近 3 年，且是滾動視窗，每過一天最舊的一天就取不到。更早的資料用 FinMind 補：

```bash
export FINMIND_TOKEN=...         # 免費註冊取得；匿名額度很小
twtm futures backfill --source finmind --start 2020-01-01
```

額度用盡時會中止，重跑會從中斷處繼續。期交所與 FinMind 資料重疊時，以期交所為準。

### 大盤籌碼

```bash
twtm chips update                      # 期交所 P/C 比、大額交易人（3 年）＋最近 120 個交易日融資融券借券
twtm chips backfill --start 2025-01-01 # 回補更早的融資融券與借券賣出餘額（由近到遠，可中斷續跑）
```

`twtm daily` 已包含 `chips update`。融資融券、借券每個交易日每個市場各 2 個請求（證交所 5 秒間隔），
第一次約 30 分鐘；之後每天只補新的一天。維持率估算需要當天個股收盤（`price_daily`），
有收盤的融資張數低於 97% 時不計算。分點（券商進出）資料需付費，未納入。

### 非法人多空比口徑（估算）

```
全市場 OI    = 一般時段所有到期月份（含週契約、不含價差組合）未沖銷契約數加總
非法人多空比 = (三大法人空單 − 三大法人多單) / 全市場 OI
```

正值＝非三大法人偏多。這是估算值，不等於散戶帳戶的實際多空比。任一身分別或 OI 缺漏時顯示「資料不全」，不以 0 代替。

## 開發

```bash
pytest                           # 離線測試，使用 tests/fixtures 的真實回應
python feasibility/probe.py      # 檢測所有資料來源是否可用
```

## 每日自動執行（Windows）

```bash
python -m venv .venv
```

```bash
.venv\Scripts\activate
```

```bash
pip install -e .
```

```bash
twtm futures backfill
```

```bash
twtm prices backfill
```

首次回補完成後，用工作排程器每個交易日 15:40 執行 `scripts\daily.bat`（期貨 → 價格 → 訊號 → 前向紀錄，輸出寫到 `data\daily.log`）：

```bash
schtasks /Create /TN "twtm daily" /TR "\"%CD%\scripts\daily.bat\"" /SC WEEKLY /D MON,TUE,WED,THU,FRI /ST 15:40
```

可以再加一個 21:40 的排程補抓晚間公布的資料（重複執行不會產生重複紀錄）。

### 前向紀錄

`twtm forward record`（每日流程會自動執行）把當天收盤後的轉弱程度，以及 bt-v1、bt-v2 所有參數組合的減碼層級寫進 `forward_log`。
**只新增、不覆寫**；超過下一個交易日 09:00 才記錄的會標記為補記。從 2026-11-12 開始，這是唯一完全沒被研究使用過的驗證資料。

```bash
twtm forward show --days 20
```

## 免責

本系統僅為輔助判斷，不構成投資建議，不提供自動交易。
