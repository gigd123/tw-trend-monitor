import pandas as pd
import pytest

from twtm import db
from twtm.ingest.macro import import_csv, parse_month, parse_ndc_csv
from twtm.site.export import strong_stocks
from twtm.site.wave import business_page, eval_when, light_of, wave_page, zigzag


@pytest.mark.parametrize("s,m", [("2026-10", "2026-10"), ("2026/1", "2026-01"), ("202610", "2026-10"),
                                 ("115年10月", "2026-10"), ("115/10", "2026-10"), ("2026年3月", "2026-03"),
                                 ("abc", None)])
def test_parse_month(s, m):
    assert parse_month(s) == m


def test_parse_ndc_csv_big5_with_preamble(tmp_path):
    text = "國家發展委員會 景氣指標\n年月,景氣對策信號綜合分數,領先指標綜合指數,領先指標不含趨勢指數\n115年9月,30,105.2,101.1\n115年10月,33,106.0,101.6\n"
    rows = parse_ndc_csv(text.encode("cp950"))
    got = {(r["series"], r["month"]): r["value"] for r in rows}
    assert got[("ndc_signal_score", "2026-10")] == 33
    assert got[("ndc_leading_index", "2026-09")] == 105.2
    assert got[("ndc_leading_notrend", "2026-10")] == 101.6
    p = tmp_path / "ndc.csv"
    p.write_bytes(text.encode("utf-8-sig"))
    conn = db.connect(":memory:")
    assert import_csv(conn, p) == 6
    page = business_page(conn)
    assert [i["light"] for i in page["items"]] == ["綠燈", "黃紅燈"]
    assert page["items"][-1]["leading"] == 106.0


def test_parse_ndc_csv_rejects_unknown_layout():
    with pytest.raises(ValueError):
        parse_ndc_csv("a,b\n1,2\n".encode())


@pytest.mark.parametrize("score,light", [(45, "紅燈"), (38, "紅燈"), (37, "黃紅燈"), (32, "黃紅燈"),
                                         (31, "綠燈"), (23, "綠燈"), (22, "黃藍燈"), (17, "黃藍燈"), (16, "藍燈"), (9, "藍燈")])
def test_light_of(score, light):
    assert light_of(score)[0] == light


def test_eval_when_is_restricted():
    v = {"close": 38633, "low_since": 35800}
    assert eval_when("close <= 42655 and low_since > 35442", v)
    assert not eval_when("low_since <= 35442", v)
    with pytest.raises(ValueError):
        eval_when("__import__('os').system('x')", v)


def _df(prices):
    idx = pd.bdate_range("2024-01-01", periods=len(prices))
    return pd.DataFrame({"open": prices, "high": prices, "low": prices, "close": prices}, index=idx, dtype=float)


def test_zigzag_threshold():
    p = [100, 110, 125, 120, 100, 95, 105, 130, 128]
    piv = zigzag(_df(p), 0.2)
    assert [(x["type"], x["price"]) for x in piv] == [("L", 100), ("H", 125), ("L", 95)]


def test_wave_page_scenarios_and_stale(tmp_path):
    toml = tmp_path / "w.toml"
    toml.write_text('''as_of = "2024-01-03"
symbol = "TAIEX"
summary = "s"
[primary]
name = "p"
text = "t"
[alternate]
name = "a"
text = "t"
[[scenarios]]
name = "上"
when = "close > 120"
since = "2024-01-01"
text = "x"
[[scenarios]]
name = "下"
when = "close <= 120"
since = "2024-01-01"
text = "y"
[[levels]]
price = 100
label = "L"
[[fib]]
name = "f"
low = 100
high = 200
''', encoding="utf-8")
    df = _df([100, 110, 125, 120, 100, 95, 105, 130, 128])
    df.index = pd.bdate_range("2020-01-01", periods=len(df))
    w = wave_page(df, toml)
    assert [s["name"] for s in w["scenarios"] if s["active"]] == ["上"]
    assert w["fib"][0]["levels"][1]["price"] == 150
    assert w["stale"] is False or isinstance(w["new_pivots"], list)


def _a(sym, s, m, l, tier, c60, c20, tv=1.0):
    reason = lambda ok: {"ok": ok, "text": ""}  # noqa: E731
    lab = {"偏多": [True] * 5, "震盪": [True, True, False, False, True], "偏空": [False] * 5}
    return {"symbol": sym, "name": sym, "market": "TWSE", "industry": "X", "close": 10, "chg1": 0, "chg5": 0,
            "chg20": c20, "chg60": c60, "dd252": 0, "turnover20_e": tv, "weakness": {"label": "正常"},
            "patterns": [], "sector": {"rank": 1, "tier": tier},
            "trend": {k: {"label": v, "reasons": [reason(x) for x in lab[v]]} for k, v in (("short", s), ("mid", m), ("long", l))}}


def test_strong_stocks_strict_first_then_near():
    xs = [_a("1101", "偏多", "偏多", "偏多", "主流候選", 0.5, 0.2),
          _a("1102", "偏多", "偏多", "偏多", "中性", 0.9, 0.9),        # 產業非主流 → 只能算接近
          _a("1103", "偏多", "偏多", "震盪", "主流候選", 0.8, 0.5),     # 長線震盪 → 接近
          _a("1104", "偏多", "偏空", "偏多", "主流候選", 0.9, 0.9),     # 中線偏空 → 排除
          _a("1105", "偏多", "偏多", "偏多", "主流候選", 0.9, 0.9, tv=0.1),  # 流動性不足 → 排除
          _a("00631L", "偏多", "偏多", "偏多", "主流候選", 0.9, 0.9)]   # ETF → 排除
    st = strong_stocks(xs, n=10)
    assert st["strict_count"] == 1
    assert [x["symbol"] for x in st["items"]][0] == "1101"
    assert {x["symbol"] for x in st["items"]} == {"1101", "1102", "1103"}
    assert [x["strict"] for x in st["items"]] == [True, False, False]


def test_repo_wave_count_has_valid_third_count():
    from twtm.site.wave import WAVE_FILE
    import tomllib
    cfg = tomllib.loads(WAVE_FILE.read_text(encoding="utf-8"))
    for key in cfg["count_order"]:
        c = cfg[key]
        assert c["name"] and c["text"] and c["short"]
        if "valid_when" in c:
            eval_when(c["valid_when"], {"close": 1, "low_since": 1})
