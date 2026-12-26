# 網站上線步驟（Windows，個人測試用）

目標：在家裡電腦更新資料、產生網站，部署到 Cloudflare Pages；用 Cloudflare Access 限定只有自己能看。想看最新資料時手動執行一次即可，不需要排程。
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

用瀏覽器打開 <http://localhost:8000/app/>（私人網站；<http://localhost:8000> 是公開首頁）。確認沒問題後按 Ctrl+C 停止。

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

完成後公開首頁是 `https://tw-trend-monitor.pages.dev`，私人網站是 `https://tw-trend-monitor.pages.dev/app/`（如果名稱被用走，wrangler 會提示，記得同步修改 `scripts\deploy.bat` 裡的 `--project-name`）。部署紀錄在 `data\deploy.log`。

## 6. 設定私人存取（重要）

私人網站（`/app/`）含個股停損停利試算，**只給自己用**，請一定要鎖起來。根目錄的「台股一週大事」與 `/market/` 是公開頁。
以下是第一次設定；從舊版（整站上鎖）改成只鎖 `/app/` 的步驟與順序見 `docs/public-site.md`。

1. Cloudflare 後台左側 **Zero Trust**（第一次會要求選方案，選 **Free**，最多 50 人免費）。
2. **Access → Applications → Add an application → Self-hosted**。
3. 建立兩個應用程式，Domain 都選 `tw-trend-monitor.pages.dev`：
   - `private-app`：Subdomain 空白，Path 共六筆 `app`、`app/*`、`app*`、`data`、`data/*`、`data*`；
   - 預覽網址用：Subdomain 填 `*`，Path 留空白（預覽網址整個鎖住）。
4. 兩個應用程式的 Policy 相同：Action 選 **Allow**，Include 選 **Emails**，填你自己的 Email。
5. 登入方式用預設的 **One-time PIN**：之後打開網站會要求輸入 Email，收信取得驗證碼即可登入。

Cloudflare 的介面偶爾會改名稱或位置；找不到時，以 Cloudflare 官方文件「Cloudflare Access：self-hosted application」為準。

## 7. 更新資料（想看最新資料時手動執行）

在桌面建立捷徑：到專案的 `scripts` 資料夾，對 `update.bat` 按右鍵 →「傳送到」→「桌面（建立捷徑）」。

之後想更新時，**雙擊桌面上的捷徑**即可。視窗會依序顯示：

1. 更新期貨、價格、全部個股、訊號、前向紀錄，並產生網站（約 5～10 分鐘）
2. 部署到 Cloudflare Pages

完成後顯示「Done.」，按任意鍵關閉。手機重新整理網站就會看到新資料。

- 建議在**收盤後（15:00 以後）**執行；法人期貨部位約 15:00 公布，融資等資料晚上才公布。
- 電腦關機或沒有執行時，網站照常可以看，顯示最後一次更新的資料（網頁右上角有資料日期）。
- 隔幾天沒更新也沒關係，下次執行會自動補齊中間的交易日。

> 選用：如果之後想改成自動更新，`scripts\daily.bat` 是給 Windows 工作排程器用的版本（不顯示視窗，輸出寫到 `data\daily.log`）。

## 常見問題

- **證交所一直失敗（HTTP 307）**：被證交所的防護擋了，等幾分鐘再重跑即可，程式會從中斷處繼續。
- **網站顯示舊資料**：手機瀏覽器可能有快取，下拉重新整理。
- **部署失敗**：先確認 `npx wrangler whoami` 顯示已登入。
