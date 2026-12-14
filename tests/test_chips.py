from datetime import date, timedelta

import pandas as pd

from conftest import FakeFetcher, fixture_bytes
from twtm import db
from twtm.ingest import chips as ingest
from twtm.site.chips import market_chips
from twtm.sources import chips as src


def test_parse_twse_margin():
    d, summary, stocks = src.parse_twse_margin(fixture_bytes("twse_margn_20261211.json"))
    assert d == "2026-12-11"
    assert summary == {"margin_lots": 8497390, "short_lots": 203135, "margin_amt_k": 423824097.0}
    assert stocks["2330"] == {"margin_lots": 27298, "short_lots": 2}
    assert stocks["00981A"]["margin_lots"] == 224015


def test_parse_tpex_margin():
    d, summary, stocks = src.parse_tpex_margin(fixture_bytes("tpex_margin_20261211.json"))
    assert d == "2026-12-11"
    assert summary == {"margin_lots": 1894680, "short_lots": 24495, "margin_amt_k": 131657762.0}
    assert stocks["6488"] == {"margin_lots": 8036, "short_lots": 41}


def test_parse_sbl():
    d, total, stocks = src.parse_twse_sbl(fixture_bytes("twse_sbl_20261211.json"))
    assert (d, total) == ("2026-12-11", 17623088476)   # 合計列
    assert stocks["2330"] == 17404514 and "合計" not in stocks and "" not in stocks
    d, total, stocks = src.parse_tpex_sbl(fixture_bytes("tpex_sbl_20261211.json"))
    assert d == "2026-12-11" and stocks["6488"] == 9753000 and total == sum(stocks.values())


def test_parse_empty_margin():
    assert src.parse_twse_margin(b'{"stat":"\xe5\xbe\x88\xe6\x8a\xb1\xe6\xad\x89"}') == (None, None, {})
    assert src.parse_tpex_margin(b'{"tables":[{"data":[]}]}') == (None, None, {})


def test_parse_pcr_and_large_trader():
    rows = src.parse_pcr(fixture_bytes("taifex_pcr_202612.csv"), "t")
    r = {x["trade_date"]: x for x in rows}["2026-12-11"]
    assert (r["put_oi"], r["call_oi"], r["oi_ratio"], r["vol_ratio"]) == (62493, 112104, 55.75, 83.91)
    lt = src.parse_large_trader(fixture_bytes("taifex_large_trader_202612.csv"), "t")
    assert {x["contract"] for x in lt} == {"TX"}
    allm = [x for x in lt if x["trade_date"] == "2026-12-10" and x["month"] == "999999" and x["trader_type"] == 0][0]
    assert (allm["top10_buy"], allm["top10_sell"], allm["market_oi"]) == (105958, 89694, 136887)


def test_month_chunks():
    assert ingest.month_chunks(date(2023, 12, 15), date(2024, 2, 10)) == [
        (date(2024, 2, 1), date(2024, 2, 10)), (date(2024, 1, 1), date(2024, 1, 31)),
        (date(2023, 12, 15), date(2023, 12, 31))]


def _seed_days(conn, days):
    for d in days:
        conn.execute("INSERT INTO price_daily(symbol, trade_date, close, source, fetched_at) "
                     "VALUES ('TAIEX', ?, 28000, 'twse', 't')", (d,))


def test_margin_backfill_stores_and_resumes(conn):
    _seed_days(conn, ["2026-12-11"])

    def responder(call):
        url = call["url"]
        if "MI_MARGN" in url:
            return fixture_bytes("twse_margn_20261211.json")
        if "TWT93U" in url:
            return fixture_bytes("twse_sbl_20261211.json")
        if "margin/balance" in url:
            return fixture_bytes("tpex_margin_20261211.json")
        if "margin/sbl" in url:
            return fixture_bytes("tpex_sbl_20261211.json")
        raise AssertionError(url)

    f = FakeFetcher(responder)
    today = date(2026, 12, 31)
    res = ingest.margin_backfill(conn, f, date(2026, 12, 1), today=today)
    assert res.stopped_reason is None and len(f.calls) == 4
    r = conn.execute("SELECT * FROM margin_stock WHERE symbol='2330'").fetchone()
    assert (r["margin_lots"], r["short_lots"], r["sbl_shares"], r["source"]) == (27298, 2, 17404514, "twse")
    m = conn.execute("SELECT * FROM margin_market WHERE market='TPEx'").fetchone()
    assert (m["margin_lots"], m["margin_amt_k"], m["sbl_shares"]) == (1894680, 131657762.0, 44143216)
    ingest.margin_backfill(conn, f, date(2026, 12, 1), today=today)
    assert len(f.calls) == 4                       # 已完成的日子不再抓


def test_margin_backfill_skips_wrong_date(conn):
    _seed_days(conn, ["2026-12-12"])   # 來源回的是 12-11 → 視為當天未公布，不寫入
    f = FakeFetcher(lambda call: fixture_bytes("twse_margn_20261211.json"))
    ingest.margin_backfill(conn, f, date(2026, 12, 1), markets=("TWSE",), today=date(2026, 12, 31))
    assert conn.execute("SELECT COUNT(*) FROM margin_stock").fetchone()[0] == 0
    assert len(f.calls) == 1


def test_market_chips_maintenance_ratio(conn):
    days = [d.strftime("%Y-%m-%d") for d in pd.bdate_range("2026-11-02", periods=30)]
    for i, d in enumerate(days):
        conn.execute("INSERT INTO price_daily(symbol, trade_date, close, source, fetched_at) "
                     "VALUES ('TAIEX', ?, 28000, 'twse', 't')", (d,))
        for sym, px, market in (("2330", 1000.0, "twse"), ("6488", 500.0, "tpex")):
            conn.execute("INSERT INTO price_daily(symbol, trade_date, close, source, fetched_at) "
                         "VALUES (?, ?, ?, ?, 't')", (sym, d, px, market))
            conn.execute("INSERT INTO margin_stock VALUES (?, ?, 100, 5, 2000000, ?, 't')", (sym, d, market))
        # 融資金額 6 萬仟元＝6,000 萬元；市值 100 張 × 1000 × 1000＝1 億 → 維持率 166.7%
        conn.execute("INSERT INTO margin_market VALUES (?, 'TWSE', 100, 60000, 5, 2000000, 'twse', 't')", (d,))
        conn.execute("INSERT INTO margin_market VALUES (?, 'TPEx', 100, 30000, 5, 2000000, 'tpex', 't')", (d,))
        conn.execute("INSERT INTO opt_pcr VALUES (?, 1, 1, 90, 1, 1, ?, 'taifex', 't')", (d, 100 + i))
        for tt, (b, s) in ((0, (500 + i, 300)), (1, (400, 300 + i))):
            conn.execute("INSERT INTO fut_large_trader VALUES (?, 'TX', '999999', ?, ?, ?, ?, ?, 1000, 'taifex', 't')",
                         (d, tt, b, s, b, s))
    ch = market_chips(conn, days[-1])
    m = ch["margin"]
    assert m["maint_twse"] == 166.7 and m["maint_tpex"] == 166.7
    assert m["amt_e"] == 0.9 and m["sbl_e"] == 30.0
    assert ch["pcr"]["oi"] == 129 and ch["pcr"]["oi_chg5"] == 5 and ch["pcr"]["oi_pct1y"] == 1.0
    lt = ch["large"]
    assert lt["top10"] == 229 and lt["top10_chg5"] == 5 and lt["legal10"] == 100 - 29
    assert len(ch["taiex"]) == 30


def test_market_chips_missing_prices_gives_no_ratio(conn):
    d = "2026-12-11"
    conn.execute("INSERT INTO price_daily(symbol, trade_date, close, source, fetched_at) "
                 "VALUES ('TAIEX', ?, 28000, 'twse', 't')", (d,))
    conn.execute("INSERT INTO margin_stock VALUES ('2330', ?, 100, 0, 0, 'twse', 't')", (d,))
    conn.execute("INSERT INTO margin_market VALUES (?, 'TWSE', 100, 60000, 0, 0, 'twse', 't')", (d,))
    ch = market_chips(conn, d)
    assert ch["margin"]["maint_twse"] is None


def test_market_chips_none_without_data():
    conn = db.connect(":memory:")
    assert market_chips(conn, None) is None
    _seed_days(conn, [(date(2026, 12, 1) + timedelta(days=i)).isoformat() for i in range(3)])
    assert market_chips(conn, "2026-12-03") is None
