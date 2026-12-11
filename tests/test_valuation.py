from pathlib import Path

import pandas as pd
import pytest

from twtm import db
from twtm.ingest.valuation import market_pe, parse
from twtm.site.export import pe_river

FX = Path(__file__).parent / "fixtures"


def test_parse_new_format_has_close():
    rows = {r["symbol"]: r for r in parse((FX / "twse_bwibbu_20261209.json").read_bytes())}
    assert rows["1101"]["pe"] == 69.14 and rows["1101"]["close"] == 24.2


def test_parse_old_format_without_close():
    rows = parse((FX / "twse_bwibbu_20130131.json").read_bytes())
    assert rows and all(r["close"] is None for r in rows) and rows[0]["pe"] == 18.39


def test_market_pe_is_cap_weighted_harmonic_and_skips_losses():
    rows = [{"symbol": "A", "pe": 10.0, "close": 100.0}, {"symbol": "B", "pe": 20.0, "close": 100.0},
            {"symbol": "C", "pe": None, "close": 100.0}]
    pe, cov, n = market_pe(rows, {"A": 1.0, "B": 1.0, "C": 2.0})
    # 市值 100＋100，盈餘 10＋5 → 200 / 15
    assert pe == pytest.approx(200 / 15) and cov == pytest.approx(0.5) and n == 2


def test_pe_river_uses_latest_eps_and_close():
    conn = db.connect(":memory:")
    conn.execute("INSERT INTO market_valuation VALUES ('2026-10-30', 20, 2000, 40000, 0.99, 800, 't', 't')")
    conn.execute("INSERT INTO market_valuation VALUES ('2026-11-30', 19, 2100, 39900, 0.99, 800, 't', 't')")
    tw = pd.DataFrame({"close": [37800.0]}, index=pd.to_datetime(["2026-12-11"]))
    r = pe_river(conn, tw)
    assert r["pe"] == pytest.approx(18.0) and r["eps"] == 2100
    assert r["items"][-1]["t"] == "2026-12-11"
    lv = {x["m"]: x["price"] for x in r["levels"]}
    assert lv[18] == 37800 and lv[22] == 46200
    assert r["pe_pct"] == 0          # 18 倍低於歷史兩個月
