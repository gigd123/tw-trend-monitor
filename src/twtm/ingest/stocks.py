"""全市場個股日行情回補與每日更新。

- 交易日曆取自加權指數（price_daily TAIEX），由近到遠回補，最近的資料先到。
- 寫入 price_daily（symbol＝股票代號）。
- 除權息：參考價（收盤 − 漲跌價差）與前一日收盤不同時，推得一筆 corporate_action（source=inferred）。
- 每一天兩個市場各一段，記在 fetch_log，可中斷續跑。
"""

from __future__ import annotations

import logging
import sqlite3
from datetime import date, timedelta

from .. import db, today_taipei, utc_now_iso
from ..http import Fetcher
from ..sources import stocks as src
from .futures import SETTLE_DAYS, Result

log = logging.getLogger(__name__)

ADJ_TOLERANCE = 0.002     # 參考價與前日收盤差超過 0.2% 才視為除權息（排除跳動單位誤差）


def trading_days(conn: sqlite3.Connection, start: date, end: date) -> list[date]:
    rows = conn.execute("SELECT trade_date FROM price_daily WHERE symbol='TAIEX' "
                        "AND trade_date BETWEEN ? AND ? ORDER BY trade_date DESC",
                        (start.isoformat(), end.isoformat())).fetchall()
    return [date.fromisoformat(r[0]) for r in rows]


def _store(conn: sqlite3.Connection, quotes: list[dict], source: str) -> int:
    rows = [{k: q[k] for k in ("symbol", "trade_date", "open", "high", "low", "close",
                               "volume", "turnover")} | {"source": source, "fetched_at": q["fetched_at"]}
            for q in quotes if q["close"] is not None]
    n = db.upsert(conn, "price_daily", rows, ("symbol", "trade_date"))
    now = utc_now_iso()
    conn.executemany(
        "INSERT INTO stock_info(symbol, name, market, updated_at) VALUES (?, ?, ?, ?) "
        "ON CONFLICT(symbol) DO UPDATE SET name=excluded.name, market=excluded.market, "
        "updated_at=excluded.updated_at",
        [(q["symbol"], q["name"], q["market"], now) for q in quotes])
    return n


NEXT_REF_TOLERANCE = 0.006   # 次日漲跌停中間值有升降單位誤差，門檻放寬


def _adjacent_days(conn: sqlite3.Connection, d: str) -> tuple[str | None, str | None]:
    prev = conn.execute("SELECT MAX(trade_date) FROM price_daily WHERE symbol='TAIEX' AND trade_date<?",
                        (d,)).fetchone()[0]
    nxt = conn.execute("SELECT MIN(trade_date) FROM price_daily WHERE symbol='TAIEX' AND trade_date>?",
                       (d,)).fetchone()[0]
    return prev, nxt


def infer_adjustments(conn: sqlite3.Connection, quotes: list[dict]) -> int:
    """推得除權息（source=inferred）：

    1. 參考價（收盤 − 漲跌價差）≠ 前一交易日收盤。只在前一筆資料剛好是上一個交易日時判斷，
       避免冷門股沒成交的日子造成誤判。
    2. 上櫃除權息當天漲跌欄是文字；改用前一天的「次日漲跌停價」中間值當隔天參考價。
    """
    if not quotes:
        return 0
    d = quotes[0]["trade_date"]
    prev_day, next_day = _adjacent_days(conn, d)
    out = []
    for q in quotes:
        if q["close"] is None:
            continue
        if q["change"] is not None and prev_day:
            prev = conn.execute("SELECT close FROM price_daily WHERE symbol=? AND trade_date=?",
                                (q["symbol"], prev_day)).fetchone()
            ref = q["close"] - q["change"]
            if prev and prev[0] and ref > 0 and abs(ref / prev[0] - 1) > ADJ_TOLERANCE:
                out.append({"symbol": q["symbol"], "ex_date": q["trade_date"], "action": "inferred",
                            "prev_close": prev[0], "ref_price": round(ref, 4), "value": prev[0] - ref,
                            "source": "inferred", "fetched_at": q["fetched_at"]})
        nref = q.get("next_ref")
        if nref and next_day and abs(nref / q["close"] - 1) > NEXT_REF_TOLERANCE:
            out.append({"symbol": q["symbol"], "ex_date": next_day, "action": "inferred",
                        "prev_close": q["close"], "ref_price": round(nref, 4), "value": q["close"] - nref,
                        "source": "inferred", "fetched_at": q["fetched_at"]})
    return db.upsert(conn, "corporate_action", out, ("symbol", "ex_date", "action"))


def _day(conn, fetcher, d: date, market: str, force: bool, today: date, result: Result):
    source = "twse" if market == "TWSE" else "tpex"
    key = d.isoformat()
    if not force and db.chunk_done(conn, source, "stock_daily", "*", key, key):
        result.chunks_skipped += 1
        return
    body = (src.fetch_twse_daily if market == "TWSE" else src.fetch_tpex_daily)(fetcher, d)
    db.save_raw(conn, source, "stock_daily", {"date": key}, 200, body)
    quotes = (src.parse_twse_daily if market == "TWSE" else src.parse_tpex_daily)(body, utc_now_iso())
    result.rows_written += _store(conn, quotes, source)
    result.chunks_fetched += 1
    if d < today - timedelta(days=SETTLE_DAYS):
        db.log_chunk(conn, source, "stock_daily", "*", key, key, len(quotes),
                     "ok" if quotes else "empty")
    conn.commit()
    log.info("%s 個股 %s：%d 檔", market, key, len(quotes))
    return quotes


def backfill(conn: sqlite3.Connection, fetcher: Fetcher, start: date, end: date | None = None,
             *, markets=("TWSE", "TPEx"), force: bool = False, today: date | None = None) -> Result:
    """由近到遠回補；單一市場失敗不影響另一個市場。"""
    today = today or today_taipei()
    result = Result()
    errors = []
    days = trading_days(conn, start, min(end or today, today))
    for market in markets:
        try:
            for d in days:
                _day(conn, fetcher, d, market, force, today, result)
        except Exception as e:  # noqa: BLE001
            conn.commit()
            errors.append(f"{market}：{type(e).__name__}: {e}")
            log.error("%s", errors[-1])
    # 除權息推算要等前一日收盤都到齊，最後依日期由遠到近補算
    infer_range(conn, start, min(end or today, today))
    if errors:
        result.stopped_reason = "；".join(errors) + "（重跑會從中斷處繼續）"
    return result


def infer_range(conn: sqlite3.Connection, start: date, end: date) -> int:
    """從已保存的原始回應重新推算除權息（不需要重新抓）。"""
    n = 0
    rows = conn.execute(
        "SELECT source, params, body, id FROM raw_fetch WHERE url='stock_daily' ORDER BY id").fetchall()
    import json as _json
    import zlib
    latest: dict[tuple[str, str], bytes] = {}
    for r in rows:
        d = _json.loads(r["params"])["date"]
        if start.isoformat() <= d <= end.isoformat():
            latest[(r["source"], d)] = zlib.decompress(r["body"])
    for (source, d), body in sorted(latest.items(), key=lambda x: x[0][1]):
        parse = src.parse_twse_daily if source == "twse" else src.parse_tpex_daily
        try:
            n += infer_adjustments(conn, parse(body, utc_now_iso()))
        except Exception as e:  # noqa: BLE001
            log.warning("推算除權息失敗 %s %s：%s", source, d, e)
    conn.commit()
    return n


def update_company_info(conn: sqlite3.Connection, fetcher: Fetcher) -> int:
    n = 0
    for market in ("TWSE", "TPEx"):
        rows = src.parse_company_info(src.fetch_company_info(fetcher, market), market)
        conn.executemany(
            "UPDATE stock_info SET industry_code=?, industry=?, capital=? WHERE symbol=?",
            [(r["industry_code"], r["industry"], r["capital"], r["symbol"]) for r in rows])
        n += len(rows)
    conn.commit()
    return n


def update(conn: sqlite3.Connection, fetcher: Fetcher, days: int = 10,
           today: date | None = None) -> Result:
    """更新最近 days 天；如果上次更新更早，從上次最後一天往後補齊（隔很久沒更新也不會漏）。"""
    today = today or today_taipei()
    start = today - timedelta(days=days)
    last = conn.execute("SELECT MAX(trade_date) FROM price_daily WHERE source IN ('twse','tpex') "
                        "AND symbol IN (SELECT symbol FROM stock_info)").fetchone()[0]
    if last:
        start = min(start, date.fromisoformat(last) - timedelta(days=3))
    return backfill(conn, fetcher, start, today, force=True, today=today)


# ---------------- 三大法人買賣超（個股）----------------

INST_DAYS = 60   # 第一次更新時回補的交易日數


def _inst_day(conn, fetcher, d: date, market: str, force: bool, today: date, result: Result):
    source = "twse" if market == "TWSE" else "tpex"
    key = d.isoformat()
    if not force and db.chunk_done(conn, source, "stock_inst", "*", key, key):
        result.chunks_skipped += 1
        return
    body = (src.fetch_twse_inst if market == "TWSE" else src.fetch_tpex_inst)(fetcher, d)
    rows = (src.parse_twse_inst if market == "TWSE" else src.parse_tpex_inst)(body, utc_now_iso())
    if rows and rows[0]["trade_date"] != key:   # 來源給了別天（當天未公布）
        rows = []
    result.rows_written += db.upsert(conn, "inst_stock", rows, ("symbol", "trade_date")) if rows else 0
    result.chunks_fetched += 1
    if d < today - timedelta(days=SETTLE_DAYS):
        db.log_chunk(conn, source, "stock_inst", "*", key, key, len(rows), "ok" if rows else "empty")
    conn.commit()
    log.info("%s 三大法人 %s：%d 檔", market, key, len(rows))


def inst_backfill(conn: sqlite3.Connection, fetcher: Fetcher, start: date, end: date | None = None,
                  *, markets=("TWSE", "TPEx"), force: bool = False, today: date | None = None) -> Result:
    """由近到遠回補個股三大法人買賣超；可中斷續跑。"""
    today = today or today_taipei()
    result = Result()
    errors = []
    days = trading_days(conn, start, min(end or today, today))  # 由近到遠
    for market in markets:
        try:
            for d in days:
                _inst_day(conn, fetcher, d, market, force or d >= today - timedelta(days=SETTLE_DAYS),
                          today, result)
        except Exception as e:  # noqa: BLE001
            conn.commit()
            errors.append(f"{market}：{type(e).__name__}: {e}")
            log.error("%s", errors[-1])
    if errors:
        result.stopped_reason = "；".join(errors) + "（重跑會從中斷處繼續）"
    return result


def inst_update(conn: sqlite3.Connection, fetcher: Fetcher, today: date | None = None) -> Result:
    """補到最新；第一次（或很久沒更新）時回補最近 INST_DAYS 個交易日。"""
    today = today or today_taipei()
    days = trading_days(conn, today - timedelta(days=INST_DAYS * 2), today)
    start = days[INST_DAYS - 1] if len(days) >= INST_DAYS else today - timedelta(days=INST_DAYS * 2)
    return inst_backfill(conn, fetcher, start, today, today=today)
