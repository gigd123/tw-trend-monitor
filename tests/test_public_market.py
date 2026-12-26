import json
import re

from twtm.site import calendar as cal
from twtm.site import public_market as pm

TREND = {k: {"label": "偏多", "score": 5, "reasons": []} for k in ("short", "mid", "long")}


def _chart(n):
    t = [f"2026-{9 + i // 22:02d}-{i % 22 + 1:02d}" for i in range(n)]
    v = [100.0 + i for i in range(n)]
    return {"t": t, "o": v, "h": v, "l": v, "c": v, "v": [1] * n, "ma10": v, "ma20": v, "ma60": v,
            "sar": v, "sar_up": [1] * n}


def _index(sym):
    return {"symbol": sym, "name": sym, "date": "2026-12-24", "close": 100, "chg1": 0.01, "chg5": 0.02, "chg20": 0.03,
            "chg60": 0.04, "dd252": -0.05, "trend": TREND, "weakness": {"level": 2, "label": "轉弱"},
            "sar": {"up": True}, "chart": _chart(66), "chart_long": _chart(260),
            "levels": [{"label": "20 日線（月線）", "price": 99, "dist": 0.01, "slope": "上揚"}], "signals": [{"id": "x"}]}


def _item(sym):
    return {"symbol": sym, "name": "名稱", "industry": "半導體業", "size": "大型", "amt_e": 1.5, "lots": 100,
            "buy_days": 4, "sell_days": 1, "vol_share": 0.02, "chg": 0.03, "close": 1000, "trend": {"short": "偏多", "mid": "偏多", "long": "偏多"}}


MARKET = {
    "generated_at": "2026-12-24T10:00:00Z", "data_date": "2026-12-24",
    "environment": {"state": "防禦模式", "note": "x", "reasons": []},
    "indices": [_index(s) for s in ("^GSPC", "^IXIC", "^SOX", "^DJI", "TAIEX", "TPEX")],
    "breadth": {"n": 1800, "above_ma20": 0.4, "above_ma60": 0.5, "limit_up_5": 30, "strong_sectors": 3},
    "sectors": [{"industry": "半導體業", "tier": "主流候選"}],
    "strong": {"items": [{"symbol": "2330"}]}, "trust": {"items": [{"symbol": "2454"}]},
    "notes": ["短中長線判斷"],
    "chips": {"margin": {"date": "2026-12-24", "amt_e": 3000, "series": {"amt": [], "maint_twse": [], "maint_tpex": [], "sbl": []}},
              "pcr": None, "large": None, "taiex": [["2026-12-24", 100]]},
}
INST = {"date": "2026-12-24", "generated_at": "x", "windows": [
    {"days": 5, "label": "近 5 日", "start": "2026-12-18", "end": "2026-12-24",
     "foreign": {"name": "外資", "total_e": 10, "buy": [_item("2330")], "sell": [_item("2317")]},
     "trust": {"name": "投信", "total_e": 2, "buy": [], "sell": []},
     "both": {"count_buy": 1, "count_sell": 0, "buy": [_item("2330") | {"foreign_e": 1, "trust_e": 0.5,
                                                                         "foreign_days": 4, "trust_days": 3}], "sell": []}}]}


def test_public_market_whitelist():
    p = pm.public_market(MARKET)
    assert [x["symbol"] for x in p["indices"]] == ["TAIEX", "TPEX"]          # 不含 Yahoo 來源的美股指數
    text = json.dumps(p, ensure_ascii=False)
    for bad in ("trend", "偏多", "weakness", "sar", "environment", "防禦模式", "strong", "sectors", "主流候選", "signals"):
        assert bad not in text, bad
    ch = p["indices"][0]["chart"]
    assert len(ch["t"]) == pm.CHART_BARS and set(ch) == set(pm.CHART_KEYS)
    t = p["indices"][0]
    assert t["slug"] == "taiex" and len(t["long"]["t"]) == 260 and "ma10" in t["long"] and "sar" not in t["long"]
    assert t["levels"] == [{"label": "20 日線（月線）", "price": 99, "dist": 0.01, "slope": "上揚"}]
    assert p["breadth"] == {"n": 1800, "above_ma20": 0.4, "above_ma60": 0.5, "limit_up_5": 30}
    assert p["chips"]["margin"]["amt_e"] == 3000


def test_public_inst_drops_judgement():
    p = pm.public_inst(INST)
    text = json.dumps(p, ensure_ascii=False)
    assert "trend" not in text and "偏多" not in text and "close" not in text
    w = p["windows"][0]
    assert w["foreign"]["buy"][0]["amt_e"] == 1.5 and w["both"]["count_buy"] == 1
    assert w["both"]["buy"][0]["trust_days"] == 3
    assert pm.public_inst(None) == {"date": None, "windows": []}


def test_build_pages_isolated_and_listed(tmp_path):
    pm.build(tmp_path, MARKET, INST, "https://example.test")
    cal.build(tmp_path, base_url="https://example.test")
    for page in ("market/index.html", "market/inst/index.html", "market/taiex/index.html", "market/tpex/index.html"):
        html = (tmp_path / page).read_text(encoding="utf-8")
        assert 'content="index, follow"' in html and "本站不提供任何投資建議" in html
        json.loads(re.search(r'<script type="application/ld\+json">(.*?)</script>', html, re.S).group(1))
        for ref in re.findall(r'(?:src|href)="(/[^"]*)"', html):
            assert ref == "/" or ref.startswith(("/market/", "/calendar/")), ref
    assert 'href="/"' in (tmp_path / "market/index.html").read_text(encoding="utf-8")
    assert 'href="/market/inst/"' in (tmp_path / "calendar/index.html").read_text(encoding="utf-8")
    for f in (tmp_path / "market").rglob("*"):
        if f.suffix in (".js", ".css", ".json") and f.name != "lightweight-charts.js":
            text = f.read_text(encoding="utf-8")
            for bad in ("/data/", "app.js", "style.css", "vendor/", "偏多", "trend"):
                assert bad not in text, f"{f.name}: {bad}"
    assert (tmp_path / "market" / "lightweight-charts.LICENSE").exists()
    robots = (tmp_path / "robots.txt").read_text()
    assert "Disallow" not in robots and "/app" not in robots
    sitemap = (tmp_path / "sitemap.xml").read_text()
    assert "https://example.test/market/</loc>" in sitemap and "https://example.test/market/inst/</loc>" in sitemap
    assert "https://example.test/market/taiex/</loc>" in sitemap
    taiex = (tmp_path / "market/taiex/index.html").read_text(encoding="utf-8")
    assert 'data-sym="TAIEX"' in taiex and "<title>TAIEX走勢與關鍵價位" in taiex
    assert "/data/" not in sitemap
