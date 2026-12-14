from pathlib import Path

import pandas as pd
import pytest

from twtm import db
from twtm.site.export import assign_size, inst_summary, trust_favorites
from twtm.sources.stocks import parse_tpex_inst, parse_twse_inst

FX = Path(__file__).parent / "fixtures"


def test_parse_twse_t86():
    rows = {r["symbol"]: r for r in parse_twse_inst((FX / "twse_t86_20261209.json").read_bytes(), "t")}
    r = rows["2330"]
    assert r["trade_date"] == "2026-12-09"
    assert r["trust_net"] == 151149 and r["dealer_net"] == 110371 and r["foreign_net"] == -3792683
    assert r["foreign_net"] + r["trust_net"] + r["dealer_net"] == r["total_net"]
    assert "00632R" in rows


def test_parse_tpex_inst():
    rows = {r["symbol"]: r for r in parse_tpex_inst((FX / "tpex_inst_20261209.json").read_bytes(), "t")}
    r = rows["6488"]
    assert r["trade_date"] == "2026-12-09"
    assert (r["foreign_net"], r["trust_net"], r["dealer_net"], r["total_net"]) == (-155414, -214999, -52618, -423031)


def test_inst_summary_streak_and_amounts():
    conn = db.connect(":memory:")
    days = [d.strftime("%Y-%m-%d") for d in pd.bdate_range("2026-11-02", periods=25)]
    trust = [100] * 20 + [-50, 200, 300, 0, 400]   # 最新一天買、前一天 0 → 連買 1 天
    for d, t in zip(days, trust):
        conn.execute("INSERT INTO inst_stock VALUES ('1101', ?, 10, ?, 0, ?, 'twse', 't')", (d, t, t + 10))
        conn.execute("INSERT INTO price_daily(symbol, trade_date, open, high, low, close, volume, turnover, source, fetched_at) "
                     "VALUES ('1101', ?, 10, 10, 10, 10, 1000, 10000, 'twse', 't')", (d,))
    s = inst_summary(conn, days[-1])["1101"]
    last20 = trust[-20:]
    assert s["trust_days20"] == sum(t > 0 for t in last20)
    assert s["trust_streak"] == 1
    assert s["trust_net20"] == sum(last20)
    assert s["trust_amt20_e"] == round(sum(last20) * 10 / 1e8, 2)
    # 指定較早的日期時，不能把之後的資料算進去
    s2 = inst_summary(conn, days[-2])["1101"]
    assert s2["trust_streak"] == 0 and s2["trust_net20"] == sum(trust[-21:-1])
    s3 = inst_summary(conn, days[-3])["1101"]
    assert s3["trust_streak"] == 2
    assert inst_summary(conn, "2027-01-01") == {}   # 最新交易日沒有法人資料 → 不顯示


def _a(sym, cap_e, close, inst=None):
    return {"symbol": sym, "name": sym, "industry": "X", "capital_e": cap_e, "close": close, "chg20": 0, "chg60": 0,
            "sector": {"tier": "主流候選"}, "inst": inst,
            "trend": {k: {"label": "偏多"} for k in ("short", "mid", "long")}}


def test_assign_size_by_market_cap_rank():
    xs = [_a(f"{1000 + i}", 100, 10 + i) for i in range(160)] + [_a("0050", 100, 999)]
    assign_size(xs)
    by = {a["symbol"]: a for a in xs}
    assert by["1159"]["mcap_rank"] == 1 and by["1159"]["size"] == "大型"
    assert by["1110"]["size"] == "大型" and by["1109"]["size"] == "中型"   # 第 50、51 名
    assert by["1009"]["size"] == "小型"
    assert "size" not in by["0050"]


def test_trust_favorites_filter_and_order():
    mk = lambda days, amt: {"trust_days20": days, "trust_amt20_e": amt, "n_days": 20}  # noqa: E731
    xs = [_a("1101", 10, 10, mk(15, 1.0)), _a("1102", 10, 10, mk(15, 3.0)),
          _a("1103", 10, 10, mk(9, 9.0)), _a("1104", 10, 10, mk(12, -1.0)), _a("00878", 10, 10, mk(20, 9))]
    tf = trust_favorites(xs)
    assert [x["symbol"] for x in tf["items"]] == ["1102", "1101"]


def test_inst_rankings_windows_and_sides():
    from twtm.site.export import inst_rankings
    conn = db.connect(":memory:")
    days = [d.strftime("%Y-%m-%d") for d in pd.bdate_range("2026-11-02", periods=20)]
    flows = {"1101": 1000, "1102": -2000, "1103": 500, "0050": 99999}
    for d in days:
        for sym, f in flows.items():
            # 1103 只有最近 5 天以前是賣超，最近 5 天買超
            t = f if sym != "1103" or d >= days[-5] else -3000
            conn.execute("INSERT INTO inst_stock VALUES (?, ?, ?, ?, 0, 0, 'twse', 't')", (sym, d, t, -t))
            conn.execute("INSERT INTO price_daily(symbol, trade_date, open, high, low, close, volume, turnover, source, fetched_at) "
                         "VALUES (?, ?, 10, 10, 10, 10, 100000, 1e6, 'twse', 't')", (sym, d))
    a = lambda s: {"symbol": s, "name": s, "industry": "X", "size": "小型", "close": 10,  # noqa: E731
                   "chart": {"t": days, "c": [10.0] * 19 + [11.0]},
                   "trend": {k: {"label": "偏多"} for k in ("short", "mid", "long")}}
    r = inst_rankings(conn, days[-1], {s: a(s) for s in flows})
    assert [w["days"] for w in r["windows"]] == [5, 10, 20]
    w5, w20 = r["windows"][0], r["windows"][2]
    assert [x["symbol"] for x in w5["foreign"]["buy"]] == ["1101", "1103"]
    assert w5["foreign"]["buy"][0]["lots"] == 5 and w5["foreign"]["buy"][0]["amt_e"] == round(5000 * 10 / 1e8, 2)
    assert [x["symbol"] for x in w20["foreign"]["sell"]] == ["1103", "1102"]   # 1103 20 日累計為賣超且較大
    assert [x["symbol"] for x in w5["trust"]["buy"]] == ["1102"]               # 投信方向相反
    assert all(x["symbol"] != "0050" for w in r["windows"] for k in ("foreign", "trust")
               for side in ("buy", "sell") for x in w[k][side])
    assert w5["foreign"]["buy"][0]["chg"] == pytest.approx(0.1)


def test_inst_rankings_both_same_direction():
    from twtm.site.export import inst_rankings
    conn = db.connect(":memory:")
    days = [d.strftime("%Y-%m-%d") for d in pd.bdate_range("2026-11-02", periods=20)]
    # (外資, 投信)：1101 兩者都買、1102 兩者都賣、1103 外資買投信賣、1104 兩者都買但只有後 5 天投信才買
    flows = {"1101": (1000, 500), "1102": (-2000, -1000), "1103": (3000, -100), "1104": (100, 0)}
    for i, d in enumerate(days):
        for sym, (f, t) in flows.items():
            if sym == "1104" and i >= 15:
                t = 50
            conn.execute("INSERT INTO inst_stock VALUES (?, ?, ?, ?, 0, 0, 'twse', 't')", (sym, d, f, t))
            conn.execute("INSERT INTO price_daily(symbol, trade_date, open, high, low, close, volume, turnover, source, fetched_at) "
                         "VALUES (?, ?, 10, 10, 10, 10, 100000, 1e6, 'twse', 't')", (sym, d))
    a = lambda s: {"symbol": s, "name": s, "industry": "X", "size": "小型", "close": 10,  # noqa: E731
                   "chart": {"t": days, "c": [10.0] * 20},
                   "trend": {k: {"label": "偏多"} for k in ("short", "mid", "long")}}
    r = inst_rankings(conn, days[-1], {s: a(s) for s in flows})
    w20 = r["windows"][2]["both"]
    assert [x["symbol"] for x in w20["buy"]] == ["1101", "1104"]
    assert [x["symbol"] for x in w20["sell"]] == ["1102"]
    assert (w20["count_buy"], w20["count_sell"]) == (2, 1)
    b = w20["buy"][0]
    assert b["amt_e"] == round(20 * 1500 * 10 / 1e8, 2) and b["foreign_e"] == round(20 * 1000 * 10 / 1e8, 2)
    assert b["buy_days"] == 20 and (b["foreign_days"], b["trust_days"]) == (20, 20)
    assert w20["buy"][1]["buy_days"] == 5 and w20["buy"][1]["trust_days"] == 5
    assert w20["sell"][0]["sell_days"] == 20 and w20["sell"][0]["lots"] == -60
