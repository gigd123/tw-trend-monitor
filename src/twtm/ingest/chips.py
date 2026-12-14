"""大盤籌碼回補與每日更新（融資融券、借券賣出、Put/Call 比、台指期大額交易人）。

- 融資融券＋借券：每個交易日、每個市場兩個請求（證交所 5 秒間隔），由近到遠，可中斷續跑。
  每日更新第一次跑時回補最近 CHIPS_DAYS 個交易日；更早的用 `twtm chips backfill --start`。
- Put/Call 比、大額交易人：期交所 CSV，按月一段，回補到期交所 3 年視窗起點（約 70 個請求）。
"""

from __future__ import annotations

import logging
import sqlite3
from datetime import date, timedelta

from .. import db, today_taipei, utc_now_iso
from ..http import Fetcher
from ..sources import chips as src
from ..sources.taifex import OutOfWindow, window_start
from .futures import SETTLE_DAYS, Result
from .stocks import trading_days

log = logging.getLogger(__name__)

CHIPS_DAYS = 120   # 第一次更新時回補的交易日數（約半年）

_FETCH = {"TWSE": (src.fetch_twse_margin, src.parse_twse_margin, src.fetch_twse_sbl, src.parse_twse_sbl),
          "TPEx": (src.fetch_tpex_margin, src.parse_tpex_margin, src.fetch_tpex_sbl, src.parse_tpex_sbl)}


def _margin_day(conn, fetcher, d: date, market: str, force: bool, today: date, result: Result) -> None:
    source = "twse" if market == "TWSE" else "tpex"
    key = d.isoformat()
    if not force and db.chunk_done(conn, source, "margin", "*", key, key):
        result.chunks_skipped += 1
        return
    fm, pm, fs, ps = _FETCH[market]
    md, summary, mstocks = pm(fm(fetcher, d))
    ok = md == key and summary is not None
    if ok:
        sd, sbl_total, sstocks = ps(fs(fetcher, d))
        if sd != key:            # 借券當天未公布：先只存融資融券，下次再補
            sbl_total, sstocks, ok = None, {}, False
        now = utc_now_iso()
        syms = set(mstocks) | set(sstocks)
        rows = [{"symbol": s, "trade_date": key,
                 "margin_lots": (mstocks.get(s) or {}).get("margin_lots"),
                 "short_lots": (mstocks.get(s) or {}).get("short_lots"),
                 "sbl_shares": sstocks.get(s), "source": source, "fetched_at": now} for s in sorted(syms)]
        result.rows_written += db.upsert(conn, "margin_stock", rows, ("symbol", "trade_date"))
        db.upsert(conn, "margin_market", [{"trade_date": key, "market": market, **summary,
                                           "sbl_shares": sbl_total, "source": source, "fetched_at": now}],
                  ("trade_date", "market"))
    result.chunks_fetched += 1
    if d < today - timedelta(days=SETTLE_DAYS) and (ok or md is None):
        db.log_chunk(conn, source, "margin", "*", key, key, len(mstocks), "ok" if ok else "empty")
    conn.commit()
    log.info("%s 融資融券／借券 %s：%d 檔%s", market, key, len(mstocks), "" if ok else "（未完整）")


def margin_backfill(conn: sqlite3.Connection, fetcher: Fetcher, start: date, end: date | None = None,
                    *, markets=("TWSE", "TPEx"), force: bool = False, today: date | None = None) -> Result:
    """由近到遠回補融資融券與借券賣出餘額；可中斷續跑（TWSE 擋住時等一下再跑）。"""
    today = today or today_taipei()
    result, errors = Result(), []
    days = trading_days(conn, start, min(end or today, today))
    for market in markets:
        try:
            for d in days:
                _margin_day(conn, fetcher, d, market, force or d >= today - timedelta(days=SETTLE_DAYS),
                            today, result)
        except Exception as e:  # noqa: BLE001
            conn.commit()
            errors.append(f"{market}：{type(e).__name__}: {e}")
            log.error("%s", errors[-1])
    if errors:
        result.stopped_reason = "；".join(errors) + "（重跑會從中斷處繼續）"
    return result


def month_chunks(start: date, end: date) -> list[tuple[date, date]]:
    """[start, end] 切成日曆月，由近到遠。"""
    out, m = [], date(end.year, end.month, 1)
    while m >= date(start.year, start.month, 1):
        nxt = date(m.year + (m.month == 12), m.month % 12 + 1, 1)
        out.append((max(m, start), min(nxt - timedelta(days=1), end)))
        m = date(m.year - (m.month == 1), (m.month - 2) % 12 + 1, 1)
    return out


def taifex_backfill(conn: sqlite3.Connection, fetcher: Fetcher, start: date | None = None,
                    today: date | None = None, force: bool = False) -> Result:
    """Put/Call 比與台指期大額交易人，按月回補（預設到期交所 3 年視窗起點）。"""
    today = today or today_taipei()
    start = max(start or date(2000, 1, 1), window_start(today))
    result = Result()
    for dataset, fetch, parse, table, key in (
            ("pcr", src.fetch_pcr, src.parse_pcr, "opt_pcr", ("trade_date",)),
            ("large_trader", src.fetch_large_trader, src.parse_large_trader, "fut_large_trader",
             ("trade_date", "contract", "month", "trader_type"))):
        for s, e in month_chunks(start, today):
            settled = e < today - timedelta(days=SETTLE_DAYS)
            if not force and settled and db.chunk_done(conn, "taifex", dataset, "*", s.isoformat(), e.isoformat()):
                result.chunks_skipped += 1
                continue
            try:
                rows = parse(fetch(fetcher, s, e), utc_now_iso())
            except OutOfWindow as ex:
                log.warning("期交所 %s %s～%s：%s", dataset, s, e, ex)
                break
            except Exception as ex:  # noqa: BLE001
                conn.commit()
                result.stopped_reason = f"{dataset} {s}～{e}：{type(ex).__name__}: {ex}（重跑會從中斷處繼續）"
                log.error("%s", result.stopped_reason)
                return result
            result.rows_written += db.upsert(conn, table, rows, key)
            result.chunks_fetched += 1
            if settled:
                db.log_chunk(conn, "taifex", dataset, "*", s.isoformat(), e.isoformat(), len(rows),
                             "ok" if rows else "empty")
            conn.commit()
            log.info("期交所 %s %s～%s：%d 筆", dataset, s, e, len(rows))
    return result


def update(conn: sqlite3.Connection, fetcher: Fetcher, today: date | None = None) -> Result:
    """每日更新：期交所（缺的月份全補）＋融資融券借券（最近 CHIPS_DAYS 個交易日內缺的補齊）。"""
    today = today or today_taipei()
    r1 = taifex_backfill(conn, fetcher, today=today)
    days = trading_days(conn, today - timedelta(days=CHIPS_DAYS * 2), today)
    start = days[CHIPS_DAYS - 1] if len(days) >= CHIPS_DAYS else today - timedelta(days=CHIPS_DAYS * 2)
    r2 = margin_backfill(conn, fetcher, start, today, today=today)
    r = Result(r1.chunks_fetched + r2.chunks_fetched, r1.chunks_skipped + r2.chunks_skipped,
               r1.rows_written + r2.rows_written,
               "；".join(x for x in (r1.stopped_reason, r2.stopped_reason) if x) or None)
    return r
