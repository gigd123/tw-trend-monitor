# 網站上線步驟（Windows，個人測試用）

目標：家裡電腦每天收盤後更新資料、產生網站，部署到 Cloudflare Pages；用 Cloudflare Access 限定只有自己能看。
費用：免費（之後想用自己的網域，一年約 NT$400）。

預估時間：第一次約 1～2 小時，大部分是等資料回補。

---

## 1. 安裝工具（一次）

1. **Python 3.11 以上**：<https://www.python.org/downloads/>，安裝時勾選「Add python.exe to PATH」。
2. **Node.js LTS**：<https://nodejs.org/>（部署工具 wrangler 需要）。
3. **Git**：<https://git-scm.com/download/win>。

## 2. 下載專案、建立環境（一次）

在「命令提示字元」執行：

```bash
git clone https://github.com/gigd123/tw-trend-monitor.git
```

```bash
cd tw-trend-monitor
```

```bash
git checkout claude/magical-meitner-8v4jjr
```

```bash
python -m venv .venv
```

```bash
.venv\Scripts\activate
```

```bash
pip install -e .
```

## 3. 回補歷史資料（一次，約 1～2 小時，可中斷續跑）

依序執行（中斷了就重跑同一行，會從中斷處繼續）：

```bash
twtm prices backfill
```

```bash
twtm futures backfill
```

```bash
twtm stocks backfill --start 2025-09-15
```

全部個股約 14 個月，每天上市、上櫃各一個請求。證交所有限速，請耐心等候。

完成後檢查：

```bash
twtm prices check
```

## 4. 產生網站並在本機預覽

```bash
twtm site build
```

```bash
python -m http.server 8000 --directory site
```

用瀏覽器打開 <http://localhost:8000>。確認沒問題後按 Ctrl+C 停止。

## 5. 部署到 Cloudflare Pages（一次設定）

1. 到 <https://dash.cloudflare.com/sign-up> 註冊免費帳號。
2. 登入 wrangler（會開瀏覽器授權）：

```bash
npx wrangler login
```

3. 建立 Pages 專案：

```bash
npx wrangler pages project create tw-trend-monitor --production-branch main
```

4. 第一次部署：

```bash
scripts\deploy.bat
```

完成後網址是 `https://tw-trend-monitor.pages.dev`（如果名稱被用走，wrangler 會提示，記得同步修改 `scripts\deploy.bat` 裡的 `--project-name`）。部署紀錄在 `data\deploy.log`。

## 6. 設定私人存取（重要）

網站含個股停損停利試算，**只給自己用**，請一定要鎖起來：

1. Cloudflare 後台左側 **Zero Trust**（第一次會要求選方案，選 **Free**，最多 50 人免費）。
2. **Access → Applications → Add an application → Self-hosted**。
3. Application domain 填 `tw-trend-monitor.pages.dev`；再新增一筆 `*.tw-trend-monitor.pages.dev`（預覽網址）。
4. Policy：Action 選 **Allow**，Include 選 **Emails**，填你自己的 Email。
5. 登入方式用預設的 **One-time PIN**：之後打開網站會要求輸入 Email，收信取得驗證碼即可登入。

Cloudflare 的介面偶爾會改名稱或位置；找不到時，以 Cloudflare 官方文件「Cloudflare Access：self-hosted application」為準。

## 7. 每天自動更新

`scripts\daily.bat` 會依序執行：期貨 → 價格 → 全部個股 → 訊號 → 前向紀錄 → 產生網站 → 部署。

```bash
schtasks /Create /TN "twtm daily" /TR "\"%CD%\scripts\daily.bat\"" /SC WEEKLY /D MON,TUE,WED,THU,FRI /ST 15:40
```

建議再加一個 21:40 的排程，補抓晚間公布的資料（重複執行不會產生重複紀錄）：

```bash
schtasks /Create /TN "twtm daily night" /TR "\"%CD%\scripts\daily.bat\"" /SC WEEKLY /D MON,TUE,WED,THU,FRI /ST 21:40
```

執行紀錄：`data\daily.log`、`data\deploy.log`。

## 常見問題

- **證交所一直失敗（HTTP 307）**：被證交所的防護擋了，等幾分鐘再重跑即可，程式會從中斷處繼續。
- **網站顯示舊資料**：手機瀏覽器可能有快取，下拉重新整理。
- **部署失敗**：先確認 `npx wrangler whoami` 顯示已登入。
