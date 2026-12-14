"""SQLite 儲存。

原則（規格 §15.2）：
- 原始回應（raw_fetch）與解析後資料分開保存，格式改版時可以重新解析。
- 每筆資料帶 source 與 fetched_at。
- 同一筆資料有多個來源時，依 SOURCE_PRIORITY 決定保留哪個；官方優先。
"""

from __future__ import annotations

import hashlib
import json
import os
import sqlite3
import zlib
from pathlib import Path

from . import utc_now_iso

DEFAULT_DB = Path(os.environ.get("TWTM_DB", "data/twtm.db"))

# 數字越大越優先。低優先來源不能覆蓋高優先來源的資料。
SOURCE_PRIORITY = {"taifex": 2, "twse": 2, "tpex": 2, "ndc": 2, "ndc_csv": 2, "yahoo": 1, "finmind": 1, "inferred": 0}

SCHEMA_VERSION = 9

SCHEMA = """
CREATE TABLE IF NOT EXISTS meta (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

-- 每次 HTTP 請求的原始回應（zlib 壓縮）
CREATE TABLE IF NOT EXISTS raw_fetch (
    id          INTEGER PRIMARY KEY,
    source      TEXT NOT NULL,
    url         TEXT NOT NULL,
    params      TEXT NOT NULL,
    fetched_at  TEXT NOT NULL,
    http_status INTEGER NOT NULL,
    sha256      TEXT NOT NULL,
    body        BLOB NOT NULL
);

-- 回補進度：完成的查詢區段，用來中斷後續跑
CREATE TABLE IF NOT EXISTS fetch_log (
    source     TEXT NOT NULL,
    dataset    TEXT NOT NULL,
    key        TEXT NOT NULL,   -- 商品代碼或 '*'
    start_date TEXT NOT NULL,
    end_date   TEXT NOT NULL,
    rows       INTEGER NOT NULL,
    status     TEXT NOT NULL,   -- ok | empty | out_of_window
    fetched_at TEXT NOT NULL,
    PRIMARY KEY (source, dataset, key, start_date, end_date)
);

-- 期貨三大法人：各期貨契約，口數與千元
CREATE TABLE IF NOT EXISTS fut_institutional (
    trade_date       TEXT NOT NULL,
    product          TEXT NOT NULL,  -- TX | MTX | TMF
    investor         TEXT NOT NULL,  -- dealer | trust | foreign
    long_trade_vol   INTEGER,
    long_trade_val_k INTEGER,
    short_trade_vol  INTEGER,
    short_trade_val_k INTEGER,
    long_oi          INTEGER NOT NULL,
    long_oi_val_k    INTEGER,
    short_oi         INTEGER NOT NULL,
    short_oi_val_k   INTEGER,
    source           TEXT NOT NULL,
    fetched_at       TEXT NOT NULL,
    PRIMARY KEY (trade_date, product, investor)
);

-- 期貨每日行情（不含價差組合）
CREATE TABLE IF NOT EXISTS fut_daily (
    trade_date TEXT NOT NULL,
    product    TEXT NOT NULL,
    contract   TEXT NOT NULL,  -- 202611、202611W2
    session    TEXT NOT NULL,  -- regular | after_hours
    open       REAL,
    high       REAL,
    low        REAL,
    close      REAL,
    settle     REAL,
    volume     INTEGER,
    oi         INTEGER,        -- 盤後時段為 NULL
    source     TEXT NOT NULL,
    fetched_at TEXT NOT NULL,
    PRIMARY KEY (trade_date, product, contract, session)
);

-- ===== v2：價格資料（docs/mvp-spec-v1.2.md §7.1）=====

-- 標的主檔：指數、個股、ETF、海外指數；未來的產業籃子也放這裡
CREATE TABLE IF NOT EXISTS instrument (
    symbol   TEXT PRIMARY KEY,   -- TAIEX, TPEX, 2330, ^SOX, ^IXIC
    name     TEXT NOT NULL,
    kind     TEXT NOT NULL,      -- index | stock | etf | basket
    market   TEXT NOT NULL,      -- TWSE | TPEx | US
    currency TEXT NOT NULL,      -- TWD | USD
    listed   TEXT,
    delisted TEXT
);

-- 日 K（未調整價格）。OHLC 與量能來自不同端點時，各自寫入對應欄位
CREATE TABLE IF NOT EXISTS price_daily (
    symbol     TEXT NOT NULL,
    trade_date TEXT NOT NULL,    -- 該市場的交易日
    open REAL, high REAL, low REAL, close REAL,
    volume     INTEGER,          -- 股數；無資料為 NULL（費半）
    turnover   REAL,             -- 成交金額（元，原幣別）
    source     TEXT NOT NULL,
    fetched_at TEXT NOT NULL,
    PRIMARY KEY (symbol, trade_date)
);

-- 除權息（所有上市股票；還原價由此即時計算，不存表）
CREATE TABLE IF NOT EXISTS corporate_action (
    symbol     TEXT NOT NULL,
    ex_date    TEXT NOT NULL,
    action     TEXT NOT NULL,    -- dividend | rights | both
    prev_close REAL,             -- 除權息前收盤價
    ref_price  REAL,             -- 除權息參考價
    value      REAL,             -- 權值＋息值
    source     TEXT NOT NULL,
    fetched_at TEXT NOT NULL,
    PRIMARY KEY (symbol, ex_date, action)
);

-- ===== v3：訊號事件（mvp-spec-v1.2 §7.2）=====
-- 可由價格重算；存表是為了每日警報與歷史紀錄
CREATE TABLE IF NOT EXISTS signal_event (
    scope        TEXT NOT NULL,   -- market | symbol:2330 | sector:PCB
    symbol       TEXT NOT NULL,   -- 計算所依據的標的
    signal_id    TEXT NOT NULL,   -- V0_base 等
    rule_version TEXT NOT NULL,   -- 訊號設定檔版本
    signal_date  TEXT NOT NULL,   -- 訊號成立且可得知的日期
    anchor_date  TEXT NOT NULL,   -- 事件發生日（跳空當日）
    strength     REAL,            -- 跳空幅度（ATR）
    detail       TEXT,            -- JSON：觸發條件數值
    computed_at  TEXT NOT NULL,
    PRIMARY KEY (scope, symbol, signal_id, rule_version, signal_date)
);

-- ===== v4：前向紀錄（只新增、不覆寫）=====
-- 每個交易日收盤後記錄當時的轉弱程度與各減碼組合的層級，作為未參與研究的驗證資料
CREATE TABLE IF NOT EXISTS forward_log (
    trade_date   TEXT NOT NULL,
    symbol       TEXT NOT NULL,
    rule_version TEXT NOT NULL,   -- 轉弱程度版本（pw-v1）
    level        INTEGER,         -- 0 正常 1 初步 2 明顯 3 惡化
    label        TEXT,
    state_a      INTEGER, state_b INTEGER, state_c INTEGER,
    close        REAL,
    tiers        TEXT NOT NULL,   -- JSON：{"bt-v2|100%/70%/score3": 層級, ...}（t 日收盤決定、t+1 開盤執行）
    recorded_at  TEXT NOT NULL,   -- UTC
    late         INTEGER NOT NULL,-- 1 = 超過下一個交易日開盤才記錄（補記）
    PRIMARY KEY (trade_date, symbol, rule_version)
);

-- ===== v5：個股基本資料 =====
CREATE TABLE IF NOT EXISTS stock_info (
    symbol        TEXT PRIMARY KEY,
    name          TEXT NOT NULL,     -- 行情表上的證券名稱
    market        TEXT NOT NULL,     -- TWSE | TPEx
    industry_code TEXT,
    industry      TEXT,
    capital       REAL,              -- 實收資本額（元）；ETF 等為 NULL
    updated_at    TEXT NOT NULL
);

-- ===== v6：月資料（景氣燈號等）=====
CREATE TABLE IF NOT EXISTS macro_monthly (
    series     TEXT NOT NULL,     -- ndc_signal_score | ndc_leading_index | ndc_leading_notrend
    month      TEXT NOT NULL,     -- YYYY-MM
    value      REAL NOT NULL,
    source     TEXT NOT NULL,     -- ndc | ndc_csv
    fetched_at TEXT NOT NULL,
    PRIMARY KEY (series, month)
);

-- ===== v7：個股三大法人買賣超（股數）=====
CREATE TABLE IF NOT EXISTS inst_stock (
    symbol      TEXT NOT NULL,
    trade_date  TEXT NOT NULL,
    foreign_net REAL,             -- 外資及陸資（含外資自營商）
    trust_net   REAL,             -- 投信
    dealer_net  REAL,             -- 自營商（自行買賣＋避險）
    total_net   REAL,
    source      TEXT NOT NULL,    -- twse | tpex
    fetched_at  TEXT NOT NULL,
    PRIMARY KEY (symbol, trade_date)
);
CREATE INDEX IF NOT EXISTS inst_stock_date ON inst_stock(trade_date);

-- ===== v8：大盤評價（上市股票市值加權本益比；每月最後交易日＋最新一日）=====
CREATE TABLE IF NOT EXISTS market_valuation (
    trade_date TEXT PRIMARY KEY,
    pe         REAL NOT NULL,     -- 有本益比（獲利）公司的 總市值 ÷ 總盈餘
    eps        REAL NOT NULL,     -- 加權指數收盤 ÷ pe（隱含指數 EPS，點）
    taiex      REAL NOT NULL,
    coverage   REAL,              -- 有本益比公司市值 ÷ 可計算市值
    n          INTEGER,
    source     TEXT NOT NULL,     -- twse_bwibbu
    fetched_at TEXT NOT NULL
);
-- ===== v9：大盤籌碼 =====
-- 個股信用交易與借券賣出餘額（上市＋上櫃）
CREATE TABLE IF NOT EXISTS margin_stock (
    symbol      TEXT NOT NULL,
    trade_date  TEXT NOT NULL,
    margin_lots INTEGER,          -- 融資餘額（張）
    short_lots  INTEGER,          -- 融券餘額（張）
    sbl_shares  INTEGER,          -- 借券賣出餘額（股）
    source      TEXT NOT NULL,    -- twse | tpex
    fetched_at  TEXT NOT NULL,
    PRIMARY KEY (symbol, trade_date)
);
CREATE INDEX IF NOT EXISTS margin_stock_date ON margin_stock(trade_date);

-- 市場合計（market：TWSE | TPEx）
CREATE TABLE IF NOT EXISTS margin_market (
    trade_date   TEXT NOT NULL,
    market       TEXT NOT NULL,
    margin_lots  INTEGER,         -- 融資餘額（張）
    margin_amt_k REAL,            -- 融資金額（仟元）
    short_lots   INTEGER,         -- 融券餘額（張）
    sbl_shares   INTEGER,         -- 借券賣出餘額（股）
    source       TEXT NOT NULL,
    fetched_at   TEXT NOT NULL,
    PRIMARY KEY (trade_date, market)
);

-- 選擇權 Put/Call 比（臺指選擇權等全部選擇權，期交所公布值）
CREATE TABLE IF NOT EXISTS opt_pcr (
    trade_date TEXT PRIMARY KEY,
    put_vol    INTEGER, call_vol INTEGER, vol_ratio REAL,   -- 比率為 %
    put_oi     INTEGER, call_oi  INTEGER, oi_ratio  REAL,
    source     TEXT NOT NULL,
    fetched_at TEXT NOT NULL
);

-- 期貨大額交易人未沖銷部位（目前只存 TX；month 999999＝全部月份，trader_type 0 全部／1 特定法人）
CREATE TABLE IF NOT EXISTS fut_large_trader (
    trade_date  TEXT NOT NULL,
    contract    TEXT NOT NULL,
    month       TEXT NOT NULL,
    trader_type INTEGER NOT NULL,
    top5_buy INTEGER, top5_sell INTEGER, top10_buy INTEGER, top10_sell INTEGER,
    market_oi   INTEGER,
    source      TEXT NOT NULL,
    fetched_at  TEXT NOT NULL,
    PRIMARY KEY (trade_date, contract, month, trader_type)
);
"""


def connect(path: Path | str = DEFAULT_DB) -> sqlite3.Connection:
    path = Path(path)
    if str(path) != ":memory:":
        path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, timeout=30)  # 背景程序寫入時等待鎖釋放
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    migrate(conn)
    return conn


def migrate(conn: sqlite3.Connection) -> None:
    conn.executescript(SCHEMA)
    conn.execute(
        "INSERT INTO meta(key, value) VALUES('schema_version', ?) "
        "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
        (str(SCHEMA_VERSION),),
    )
    conn.commit()


def save_raw(conn: sqlite3.Connection, source: str, url: str, params: dict | None,
             status: int, body: bytes) -> int:
    cur = conn.execute(
        "INSERT INTO raw_fetch(source, url, params, fetched_at, http_status, sha256, body) "
        "VALUES (?, ?, ?, ?, ?, ?, ?)",
        (source, url, json.dumps(params or {}, ensure_ascii=False, sort_keys=True),
         utc_now_iso(), status, hashlib.sha256(body).hexdigest(), zlib.compress(body)),
    )
    return cur.lastrowid


def load_raw(conn: sqlite3.Connection, raw_id: int) -> bytes:
    row = conn.execute("SELECT body FROM raw_fetch WHERE id=?", (raw_id,)).fetchone()
    return zlib.decompress(row["body"])


def _priority_case(table: str) -> str:
    """產生 SQL：新資料來源優先度 >= 既有資料來源優先度時才更新。"""
    cases = " ".join(f"WHEN '{s}' THEN {p}" for s, p in SOURCE_PRIORITY.items())
    return (f"(CASE excluded.source {cases} ELSE 0 END) >= "
            f"(CASE {table}.source {cases} ELSE 0 END)")


def upsert(conn: sqlite3.Connection, table: str, rows: list[dict], key: tuple[str, ...]) -> int:
    """依主鍵寫入；遵守來源優先順序。回傳實際寫入（新增或更新）的筆數。"""
    if not rows:
        return 0
    cols = list(rows[0].keys())
    updates = ", ".join(f"{c}=excluded.{c}" for c in cols if c not in key)
    sql = (
        f"INSERT INTO {table}({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))}) "
        f"ON CONFLICT({', '.join(key)}) DO UPDATE SET {updates} WHERE {_priority_case(table)}"
    )
    before = conn.total_changes
    conn.executemany(sql, [tuple(r[c] for c in cols) for r in rows])
    return conn.total_changes - before


def log_chunk(conn: sqlite3.Connection, source: str, dataset: str, key: str,
              start: str, end: str, rows: int, status: str) -> None:
    conn.execute(
        "INSERT INTO fetch_log VALUES (?, ?, ?, ?, ?, ?, ?, ?) "
        "ON CONFLICT(source, dataset, key, start_date, end_date) DO UPDATE SET "
        "rows=excluded.rows, status=excluded.status, fetched_at=excluded.fetched_at",
        (source, dataset, key, start, end, rows, status, utc_now_iso()),
    )


def chunk_done(conn: sqlite3.Connection, source: str, dataset: str, key: str,
               start: str, end: str) -> bool:
    return conn.execute(
        "SELECT 1 FROM fetch_log WHERE source=? AND dataset=? AND key=? "
        "AND start_date=? AND end_date=?",
        (source, dataset, key, start, end),
    ).fetchone() is not None
