"""大盤籌碼儀表板（市場總覽）：融資餘額與維持率估算、借券賣出餘額、Put/Call 比、台指期大額交易人。

全部是參考資訊，沒有回測驗證；不參與市場環境判斷。
"""

from __future__ import annotations

import sqlite3

from ..metrics.futures import positions

N_DAYS = 250          # 圖表最多一年
MIN_COVERAGE = 0.97   # 維持率估算：有收盤價的融資張數占比低於此值就不算


def _chg(series: list[list], n: int) -> float | None:
    if len(series) <= n or series[-1][1] is None or series[-1 - n][1] is None:
        return None
    return round(series[-1][1] - series[-1 - n][1], 2)


def last(s: list[list]):
    return s[-1][1] if s else None


def _pct_rank(vals: list[float], v: float) -> float | None:
    return round(sum(x <= v for x in vals) / len(vals), 3) if vals else None


def margin(conn: sqlite3.Connection, start: str) -> dict | None:
    """融資金額（億）、融資維持率估算（上市、上櫃）、融券張數、借券賣出餘額市值（億）。

    維持率估算 ＝ Σ(個股融資餘額張數 × 1000 × 當日收盤) ÷ 融資金額。
    收盤用未還原價；ETF 也在融資金額內，一併計入。
    """
    mk = {}
    for r in conn.execute("SELECT * FROM margin_market WHERE trade_date >= ? ORDER BY trade_date", (start,)):
        mk.setdefault(r["trade_date"], {})[r["market"]] = dict(r)
    if not mk:
        return None
    val = {}
    for r in conn.execute(
            "SELECT m.trade_date d, m.source src, SUM(m.margin_lots * 1000.0 * p.close) mv, "
            "SUM(CASE WHEN p.close IS NULL THEN 0 ELSE m.margin_lots END) lots_px, SUM(m.margin_lots) lots, "
            "SUM(m.sbl_shares * p.close) sbl_v "
            "FROM margin_stock m LEFT JOIN price_daily p ON p.symbol = m.symbol AND p.trade_date = m.trade_date "
            "WHERE m.trade_date >= ? GROUP BY m.trade_date, m.source", (start,)):
        val[(r["d"], "TWSE" if r["src"] == "twse" else "TPEx")] = dict(r)

    def ratio(d, m):
        x, v = mk[d].get(m), val.get((d, m))
        if not x or not v or not x["margin_amt_k"] or not v["lots"] or v["lots_px"] / v["lots"] < MIN_COVERAGE:
            return None
        return round(v["mv"] / (x["margin_amt_k"] * 1000) * 100, 1)

    amt, maint_tw, maint_otc, sbl, short = [], [], [], [], []
    for d in sorted(mk):
        both = [mk[d].get(m) for m in ("TWSE", "TPEx")]
        if all(both):
            amt.append([d, round(sum(x["margin_amt_k"] for x in both) / 1e5, 1)])
            short.append([d, sum(x["short_lots"] or 0 for x in both)])
            sv = [val.get((d, m), {}).get("sbl_v") for m in ("TWSE", "TPEx")]
            if None not in sv and all(x["sbl_shares"] is not None for x in both):
                sbl.append([d, round(sum(sv) / 1e8, 1)])
        maint_tw.append([d, ratio(d, "TWSE")])
        maint_otc.append([d, ratio(d, "TPEx")])
    maint_tw = [p for p in maint_tw if p[1] is not None]
    maint_otc = [p for p in maint_otc if p[1] is not None]
    return {
        "date": max(mk), "amt_e": last(amt), "amt_chg5": _chg(amt, 5), "amt_chg20": _chg(amt, 20),
        "maint_twse": last(maint_tw), "maint_tpex": last(maint_otc),
        "maint_date": maint_tw[-1][0] if maint_tw else None,
        "short_lots": last(short), "short_chg5": _chg(short, 5),
        "sbl_e": last(sbl), "sbl_chg5": _chg(sbl, 5), "sbl_chg20": _chg(sbl, 20),
        "series": {"amt": amt[-N_DAYS:], "maint_twse": maint_tw[-N_DAYS:], "maint_tpex": maint_otc[-N_DAYS:],
                   "sbl": sbl[-N_DAYS:], "short": short[-N_DAYS:]},
    }


def pcr(conn: sqlite3.Connection, start: str) -> dict | None:
    rows = conn.execute("SELECT trade_date, vol_ratio, oi_ratio FROM opt_pcr WHERE trade_date >= ? "
                        "ORDER BY trade_date", (start,)).fetchall()
    if not rows:
        return None
    oi = [[r[0], r[2]] for r in rows if r[2] is not None]
    vol = [[r[0], r[1]] for r in rows if r[1] is not None]
    year = [v for _, v in oi[-250:]]
    return {"date": rows[-1][0], "oi": last(oi), "vol": last(vol),
            "oi_avg20": round(sum(v for _, v in oi[-20:]) / len(oi[-20:]), 2) if oi else None,
            "oi_pct1y": _pct_rank(year, oi[-1][1]) if oi else None,
            "oi_chg5": _chg(oi, 5),
            "series": {"oi": oi[-N_DAYS:], "vol": vol[-N_DAYS:]}}


def large_traders(conn: sqlite3.Connection, start: str) -> dict | None:
    """台指期（TX＋MTX/4＋TMF/20）全部月份：前五／前十大交易人與前十大特定法人淨部位。"""
    rows = conn.execute(
        "SELECT trade_date, trader_type, top5_buy - top5_sell n5, top10_buy - top10_sell n10, market_oi "
        "FROM fut_large_trader WHERE contract='TX' AND month='999999' AND trade_date >= ? "
        "ORDER BY trade_date", (start,)).fetchall()
    if not rows:
        return None
    top10 = [[r[0], r[3]] for r in rows if r[1] == 0]
    top5 = [[r[0], r[2]] for r in rows if r[1] == 0]
    legal10 = [[r[0], r[3]] for r in rows if r[1] == 1]
    oi = {r[0]: r[4] for r in rows if r[1] == 0}
    fut = [[p.trade_date, p.foreign_net] for p in positions(conn, "TX", start=start) if p.complete]
    d = top10[-1][0] if top10 else rows[-1][0]
    return {"date": d, "top5": last(top5), "top10": last(top10), "legal10": last(legal10), "oi": oi.get(d),
            "top10_chg5": _chg(top10, 5), "top10_chg20": _chg(top10, 20),
            "legal10_chg5": _chg(legal10, 5), "legal10_chg20": _chg(legal10, 20),
            "foreign": last(fut), "foreign_chg5": _chg(fut, 5),
            "series": {"top10": top10[-N_DAYS:], "legal10": legal10[-N_DAYS:], "foreign": fut[-N_DAYS:]}}


def market_chips(conn: sqlite3.Connection, latest: str | None) -> dict | None:
    if latest is None:
        return None
    start = conn.execute("SELECT MIN(trade_date) FROM (SELECT trade_date FROM price_daily WHERE symbol='TAIEX' "
                         "AND trade_date <= ? ORDER BY trade_date DESC LIMIT ?)", (latest, N_DAYS + 30)).fetchone()[0]
    if start is None:
        return None
    taiex = [[r[0], r[1]] for r in conn.execute(
        "SELECT trade_date, close FROM price_daily WHERE symbol='TAIEX' AND trade_date >= ? ORDER BY trade_date",
        (start,))]
    out = {"margin": margin(conn, start), "pcr": pcr(conn, start), "large": large_traders(conn, start),
           "taiex": taiex[-N_DAYS:]}
    return out if any(out[k] for k in ("margin", "pcr", "large")) else None
