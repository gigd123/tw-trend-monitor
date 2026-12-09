from pathlib import Path

import pandas as pd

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
