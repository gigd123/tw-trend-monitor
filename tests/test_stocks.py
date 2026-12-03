import numpy as np
import pandas as pd
import pytest

from twtm import db
from twtm.ingest import stocks as ingest
from twtm.site import analysis as A
from twtm.sources import stocks as src
from conftest import fixture_bytes

T = "2026-12-03T00:00:00+00:00"


def test_twse_all_stock_parse_signs_and_filters():
    rows = src.parse_twse_daily(fixture_bytes("twse_allbut0999_sample.json"), T)
    by = {r["symbol"]: r for r in rows}
    assert set(by) == {"2330", "2317", "9999"}          # 030001（權證格式）排除
    assert by["2330"]["change"] == 35.0 and by["2317"]["change"] == -2.0
    assert by["9999"]["change"] is None and by["9999"]["close"] is None   # 不比價、無成交
    assert by["2330"]["trade_date"] == "2026-11-27" and by["2330"]["market"] == "TWSE"


def test_tpex_all_stock_parse_dash_prices():
    rows = src.parse_tpex_daily(fixture_bytes("tpex_otc_20261127.json"), T)
    assert rows and all(r["market"] == "TPEx" and r["trade_date"] == "2026-11-27" for r in rows)
    assert any(r["close"] is None for r in rows)         # 「----」無成交


def _px(conn, sym, d, close):
    db.upsert(conn, "price_daily", [{"symbol": sym, "trade_date": d, "open": close, "high": close,
              "low": close, "close": close, "volume": 1, "turnover": 1.0, "source": "twse", "fetched_at": T}],
              ("symbol", "trade_date"))


def _calendar(conn, days=("2026-11-24", "2026-11-25", "2026-11-26", "2026-11-27", "2026-11-30")):
    for d in days:
        _px(conn, "TAIEX", d, 100.0)


def test_inferred_ex_rights(conn):
    _calendar(conn)
    _px(conn, "2330", "2026-11-26", 2150.0)
    q = {"symbol": "2330", "trade_date": "2026-11-27", "close": 2180.0, "change": 35.0, "fetched_at": T}
    # 參考價 = 2180 − 35 = 2145 ≠ 前收 2150 → 除息 5 元
    assert ingest.infer_adjustments(conn, [q]) == 1
    row = conn.execute("SELECT ex_date, prev_close, ref_price FROM corporate_action WHERE symbol='2330'").fetchone()
    assert tuple(row) == ("2026-11-27", 2150.0, 2145.0)
    conn.execute("DELETE FROM corporate_action")
    assert ingest.infer_adjustments(conn, [{**q, "change": 30.0}]) == 0   # 一般日


def test_illiquid_stock_gap_in_trading_is_not_ex_rights(conn):
    _calendar(conn)
    _px(conn, "9999", "2026-11-24", 10.0)          # 11/25、11/26 沒有成交
    q = {"symbol": "9999", "trade_date": "2026-11-27", "close": 10.5, "change": 0.2, "fetched_at": T}
    assert ingest.infer_adjustments(conn, [q]) == 0


def test_tpex_next_day_reference_from_limit_prices(conn):
    _calendar(conn)
    rows = src.parse_tpex_daily(fixture_bytes("tpex_otc_20261127.json"), T)
    stock = next(r for r in rows if r["symbol"] == "5347")
    assert stock["next_ref"] == pytest.approx(stock["close"], rel=0.006)   # 隔天不是除權息日
    # 模擬隔天除息 3 元：次日漲跌停以參考價 118.5 計算
    q = {**stock, "next_ref": stock["close"] - 3.0}
    assert ingest.infer_adjustments(conn, [q]) == 1
    row = conn.execute("SELECT ex_date, prev_close, ref_price FROM corporate_action").fetchone()
    assert row[0] == "2026-11-30" and row[1] == stock["close"] and row[2] == stock["close"] - 3.0


def make(rows):
    idx = pd.bdate_range("2026-01-01", periods=len(rows))
    df = pd.DataFrame(rows, columns=["open", "high", "low", "close", "volume"], index=idx, dtype=float)
    df["turnover"] = df["close"] * df["volume"]
    c = df["close"]
    for n in (5, 10, 20, 60, 120, 240):
        df[f"ma{n}"] = c.rolling(n, min_periods=n).mean()
    prev = c.shift(1)
    tr = pd.concat([df.high - df.low, (df.high - prev).abs(), (df.low - prev).abs()], axis=1).max(axis=1)
    df["atr"] = tr.rolling(14, min_periods=14).mean()
    return df


def base(n=40, p=100.0):
    return [(p, p + 1, p - 1, p, 1000)] * n


def test_breakout_and_gap_patterns_and_supports():
    rows = base()
    rows.append((101, 106, 101, 105, 3000))     # 突破前 20 日高 101，量 3 倍
    rows.append((108, 110, 107.5, 109, 3000))   # 向上跳空：最低 107.5 > 前日最高 106
    rows += [(109, 111, 108, 110, 1500)] * 3    # 缺口未回補
    df = make(rows)
    pats = A.find_patterns(df)
    kinds = {p["type"] for p in pats}
    assert {"A", "B"} <= kinds
    gap = next(p for p in pats if p["type"] == "B")
    assert gap["level"] == 106 and gap["filled"] is False
    sup = A.supports(df)
    assert any(s["kind"] == "gap" and s["price"] == 106 for s in sup)
    assert sup == sorted(sup, key=lambda s: -s["price"])


def test_filled_gap_is_not_support():
    rows = base()
    rows.append((108, 110, 107.5, 109, 3000))   # 跳空（下緣 101）
    rows.append((105, 106, 100.5, 101, 1000))   # 回補
    df = make(rows)
    assert not any(s["kind"] == "gap" for s in A.supports(df))


def test_trend_verdict_thresholds():
    up = make([(100 + i, 101 + i, 99 + i, 100.5 + i, 1000) for i in range(260)])
    tr = A.trend(up)
    assert tr["short"]["label"] == "偏多" and tr["mid"]["label"] == "偏多" and tr["long"]["label"] == "偏多"
    down = make([(400 - i, 401 - i, 399 - i, 399.5 - i, 1000) for i in range(260)])
    tr = A.trend(down)
    assert tr["short"]["label"] == "偏空" and tr["long"]["label"] == "偏空"


def test_limit_up_count():
    rows = base(30)
    rows.append((100, 110, 100, 110, 5000))     # +10%，收最高 → 漲停
    df = make(rows)
    m = A.stock_frame_metrics(df)
    assert m["limit_up_5"] == 1 and m["limit_up_60"] == 1


@pytest.mark.parametrize("code,ok", [("2330", True), ("2881A", True), ("00679B", True), ("006208", True),
                                     ("00400A", True), ("030001", False), ("712345", False)])
def test_code_filter(code, ok):
    assert bool(src.CODE_RE.match(code)) is ok
