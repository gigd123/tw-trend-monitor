"""大盤本益比（本益比河流圖用）。

證交所「個股日本益比」（BWIBBU_d，2005-09 起）提供每檔上市股票的本益比（近四季 EPS）。
大盤本益比 ＝ Σ 市值 ÷ Σ（市值 ÷ 本益比），只計有本益比（近四季獲利）的公司；
市值 ＝ 目前股本 ÷ 10 × 當日收盤（歷史股數以目前股本近似，已下市公司不計）。
舊格式沒有收盤價時，另抓當日全部個股行情（MI_INDEX）取得收盤價；不寫入 price_daily。
"""

from __future__ import annotations

import json
import logging
import sqlite3
from datetime import date, timedelta

from .. import db, today_taipei, utc_now_iso
from ..http import Fetcher
from ..sources import ParseError
from ..sources import stocks as src
from ..sources.twse import num

log = logging.getLogger(__name__)

URL = "https://www.twse.com.tw/rwd/zh/afterTrading/BWIBBU_d"
START = date(2010, 1, 1)
REFRESH_DAYS = 40     # 最近這幾天的資料每次重算（新財報公布會改變本益比）


def fetch(fetcher: Fetcher, d: date) -> bytes:
    return fetcher.request("twse", "GET", URL, params={
        "date": d.strftime("%Y%m%d"), "selectType": "ALL", "response": "json"}).content


def parse(body: bytes) -> list[dict]:
    try:
        j = json.loads(body)
    except json.JSONDecodeError as e:
        raise ParseError("證交所本益比回應不是 JSON") from e
    if j.get("stat") != "OK" or not j.get("data"):
        return []
    f = {k.strip(): i for i, k in enumerate(j["fields"])}
    if "證券代號" not in f or "本益比" not in f:
        raise ParseError(f"證交所本益比欄位改變：{j['fields']}")
    ci = f.get("收盤價")
    out = []
    for r in j["data"]:
        code = str(r[f["證券代號"]]).strip()
        if not src.CODE_RE.match(code):
            continue
        out.append({"symbol": code, "pe": num(str(r[f["本益比"]])),
                    "close": num(str(r[ci])) if ci is not None else None})
    return out


def market_pe(rows: list[dict], shares: dict[str, float]) -> tuple[float, float, int] | None:
    cap_all = cap_pe = earn = 0.0
    n = 0
    for r in rows:
        sh, px = shares.get(r["symbol"]), r.get("close")
        if not sh or not px:
            continue
        mc = sh * px
        cap_all += mc
        if r["pe"] and r["pe"] > 0:
            cap_pe += mc
            earn += mc / r["pe"]
            n += 1
    if not earn:
        return None
    return cap_pe / earn, cap_pe / cap_all, n


def target_dates(conn: sqlite3.Connection, start: date, today: date) -> list[date]:
    rows = [r[0] for r in conn.execute(
        "SELECT trade_date FROM price_daily WHERE symbol='TAIEX' AND trade_date BETWEEN ? AND ? ORDER BY trade_date",
        (start.isoformat(), today.isoformat()))]
    last_of_month: dict[str, str] = {}
    for d in rows:
        last_of_month[d[:7]] = d
    ds = sorted(set(last_of_month.values()) | ({rows[-1]} if rows else set()))
    return [date.fromisoformat(d) for d in ds]


def update(conn: sqlite3.Connection, fetcher: Fetcher, start: date = START, today: date | None = None) -> int:
    today = today or today_taipei()
    shares = {r[0]: r[1] / 10 for r in conn.execute("SELECT symbol, capital FROM stock_info WHERE capital > 0")}
    taiex = dict(conn.execute("SELECT trade_date, close FROM price_daily WHERE symbol='TAIEX'").fetchall())
    have = {r[0] for r in conn.execute("SELECT trade_date FROM market_valuation")}
    n = 0
    for d in reversed(target_dates(conn, start, today)):          # 由近到遠，可中斷續跑
        key = d.isoformat()
        if key in have and d < today - timedelta(days=REFRESH_DAYS):
            continue
        body = fetch(fetcher, d)
        db.save_raw(conn, "twse", "bwibbu", {"date": key}, 200, body)
        rows = parse(body)
        if not rows:
            log.warning("%s 沒有本益比資料", key)
            continue
        if all(r["close"] is None for r in rows):
            quotes = src.parse_twse_daily(src.fetch_twse_daily(fetcher, d), utc_now_iso())
            px = {q["symbol"]: q["close"] for q in quotes}
            for r in rows:
                r["close"] = px.get(r["symbol"])
        res = market_pe(rows, shares)
        if not res or not taiex.get(key):
            continue
        pe, cov, cnt = res
        conn.execute(
            "INSERT INTO market_valuation VALUES (?,?,?,?,?,?,?,?) ON CONFLICT(trade_date) DO UPDATE SET "
            "pe=excluded.pe, eps=excluded.eps, taiex=excluded.taiex, coverage=excluded.coverage, n=excluded.n, "
            "fetched_at=excluded.fetched_at",
            (key, round(pe, 3), round(taiex[key] / pe, 2), taiex[key], round(cov, 4), cnt, "twse_bwibbu", utc_now_iso()))
        conn.commit()
        n += 1
        log.info("本益比 %s：%.2f 倍（涵蓋 %.0f%%）", key, pe, cov * 100)
    return n
