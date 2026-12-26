"""公開版市場總覽（/market/）與法人買賣（/market/inst/）。

只從私人網站已算好的資料中，挑出「官方公布的事實數據」：
- 加權指數、櫃買指數的價格與漲跌（證交所、櫃買中心），K 線與均線；
- 大盤籌碼：融資、融資維持率（估算）、借券賣出、融券（證交所、櫃買中心），
  Put/Call 比與大額交易人、外資台指期部位（期交所）；
- 外資、投信個股買賣超排行（證交所、櫃買中心）。

刻意不放：短中長線多空判斷、市場環境、價格轉弱程度、SAR、強勢股、產業強弱分類、長線估值、
任何來自 Yahoo／FinMind 的資料（美股指數等），以及個股分析連結。
"""

from __future__ import annotations

import html
import json
import shutil
from datetime import datetime
from pathlib import Path

from .calendar import SITE_NAME
from .public import site_nav, write_robots_sitemap

WEB_DIR = Path(__file__).resolve().parents[3] / "web"
PUBLIC_INDICES = ("TAIEX", "TPEX")
CHART_BARS = 120
CHART_KEYS = ("t", "o", "h", "l", "c", "v", "ma20", "ma60")
LONG_KEYS = ("t", "o", "h", "l", "c", "v", "ma10", "ma20", "ma60")      # 指數詳細頁（約一年）
LEVEL_KEYS = ("label", "price", "dist", "slope")
INDEX_SLUG = {"TAIEX": "taiex", "TPEX": "tpex"}
INST_ITEM_KEYS = ("symbol", "name", "industry", "size", "amt_e", "lots", "buy_days", "sell_days", "vol_share", "chg",
                  "foreign_e", "trust_e", "foreign_days", "trust_days")
DISCLAIMER = ("本頁數據整理自臺灣證券交易所、證券櫃檯買賣中心、臺灣期貨交易所公開資料，僅供參考，"
              "實際以官方公布為準。本站不提供任何投資建議，也不對個股做買賣推薦。")


def _chart(ch: dict | None, keys=CHART_KEYS, bars: int | None = CHART_BARS) -> dict | None:
    if not ch or not ch.get("t"):
        return None
    n = len(ch["t"])
    cut = -bars if bars else 0
    return {k: list(ch[k][cut:]) for k in keys if isinstance(ch.get(k), list) and len(ch[k]) == n}


def public_market(market: dict) -> dict:
    """私人 market.json → 公開資料（白名單）。"""
    indices = []
    for x in market.get("indices") or []:
        if x.get("symbol") not in PUBLIC_INDICES:
            continue
        indices.append({k: x.get(k) for k in ("symbol", "name", "date", "close", "chg1", "chg5", "chg20", "chg60",
                                              "dd252")}
                       | {"slug": INDEX_SLUG[x["symbol"]],
                          "chart": _chart(x.get("chart_long") or x.get("chart")),
                          "long": _chart(x.get("chart_long") or x.get("chart"), LONG_KEYS, None),
                          "levels": [{k: lv.get(k) for k in LEVEL_KEYS if k in lv} for lv in x.get("levels") or []]})
    b = market.get("breadth") or {}
    chips = market.get("chips") or None
    if chips:
        chips = {k: chips.get(k) for k in ("margin", "pcr", "large", "taiex")}
    return {"data_date": market.get("data_date"), "generated_at": market.get("generated_at"),
            "indices": indices,
            "breadth": {k: b.get(k) for k in ("n", "above_ma20", "above_ma60", "limit_up_5")},
            "chips": chips}


def public_inst(inst: dict | None) -> dict:
    """私人 inst.json → 公開資料：拿掉多空判斷、收盤價等欄位。"""
    windows = []
    for w in (inst or {}).get("windows") or []:
        blk = {k: w.get(k) for k in ("days", "label", "start", "end")}
        for who in ("foreign", "trust", "both"):
            if not w.get(who):
                continue
            src = w[who]
            blk[who] = {k: src.get(k) for k in ("name", "total_e", "count_buy", "count_sell") if k in src}
            for side in ("buy", "sell"):
                blk[who][side] = [{k: it.get(k) for k in INST_ITEM_KEYS if k in it} for it in src.get(side) or []]
        windows.append(blk)
    return {"date": (inst or {}).get("date"), "windows": windows}


def _page(*, path: str, title: str, h1: str, desc: str, sub: str, body: str, base: str, nav: str,
          data_date: str | None, kind: str) -> str:
    e = html.escape
    url = base.rstrip("/") + path
    ld = {"@context": "https://schema.org", "@type": "Dataset", "name": h1, "description": desc, "url": url,
          "inLanguage": "zh-TW", "isAccessibleForFree": True,
          "creator": [{"@type": "Organization", "name": n} for n in ("臺灣證券交易所", "證券櫃檯買賣中心", "臺灣期貨交易所")]}
    if data_date:
        ld["dateModified"] = data_date
    return f"""<!doctype html>
<html lang="zh-Hant">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{e(title)}</title>
<meta name="description" content="{e(desc)}">
<meta name="robots" content="index, follow">
<link rel="canonical" href="{e(url)}">
<meta property="og:type" content="website">
<meta property="og:title" content="{e(title)}">
<meta property="og:description" content="{e(desc)}">
<meta property="og:url" content="{e(url)}">
<meta property="og:locale" content="zh_TW">
<meta property="og:site_name" content="{e(SITE_NAME)}">
<link rel="stylesheet" href="/market/market.css">
<script type="application/ld+json">{json.dumps(ld, ensure_ascii=False)}</script>
</head>
<body data-kind="{e(kind)}">
<header class="top">
  <a class="brand" href="/">{e(SITE_NAME)}</a>
  {nav}
  <h1>{e(h1)}</h1>
  <p class="sub">{sub}</p>
  <p class="asof" id="asof">資料日期 {e(data_date or "—")}</p>
</header>
<main id="app"><noscript><p class="muted">本頁需要啟用 JavaScript 才能顯示數據。</p></noscript><p class="muted" id="loading">載入中…</p>{body}</main>
<footer>
  <h2>資料來源</h2>
  <ul class="sources">
    <li><a href="https://www.twse.com.tw/" target="_blank" rel="noopener">臺灣證券交易所</a>（指數、融資融券、借券、三大法人）</li>
    <li><a href="https://www.tpex.org.tw/" target="_blank" rel="noopener">證券櫃檯買賣中心</a>（櫃買指數、上櫃融資融券、三大法人）</li>
    <li><a href="https://www.taifex.com.tw/" target="_blank" rel="noopener">臺灣期貨交易所</a>（Put/Call 比、大額交易人、外資期貨部位）</li>
  </ul>
  <p class="disc">{e(DISCLAIMER)}</p>
  <p class="disc">資料由站長於收盤後整理更新，可能不是最新交易日；請以頁面上的資料日期為準。</p>
  <p class="disc">圖表：<a href="https://www.tradingview.com/" target="_blank" rel="noopener">TradingView Lightweight Charts™</a></p>
</footer>
<script src="/market/lightweight-charts.js"></script>
<script src="/market/market.js"></script>
</body>
</html>
"""


def build(out: Path, market: dict, inst: dict | None, base_url: str) -> dict:
    """在 out/market/ 產生公開頁；回傳產生的頁面路徑。"""
    out = Path(out)
    root = out / "market"
    root.mkdir(parents=True, exist_ok=True)
    for name in ("market.css", "market.js"):
        shutil.copyfile(WEB_DIR / "market" / name, root / name)
    shutil.copyfile(WEB_DIR / "app" / "vendor" / "lightweight-charts.standalone.production.js", root / "lightweight-charts.js")
    shutil.copyfile(WEB_DIR / "app" / "vendor" / "lightweight-charts.LICENSE", root / "lightweight-charts.LICENSE")
    pm, pi = public_market(market), public_inst(inst)
    data = {"market": pm, "inst": pi}
    (root / "data.json").write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":"), default=str),
                                    encoding="utf-8")
    d = pm["data_date"]
    d_tag = f"（{d}）" if d else ""
    i_tag = f"（{pi['date']}）" if pi["date"] else ""
    (root / "inst").mkdir(exist_ok=True)
    pages = {
        "/market/": dict(
            title=f"台股大盤與籌碼數據｜加權指數、融資餘額、Put/Call 比、大額交易人{d_tag}",
            h1="台股大盤與籌碼數據",
            desc="加權指數與櫃買指數走勢，以及融資餘額、融資維持率、借券賣出、選擇權 Put/Call 比、"
                 "台指期大額交易人與外資部位等大盤籌碼數據，整理自證交所、櫃買中心、期交所公開資料。",
            sub="加權指數、櫃買指數與大盤籌碼。數據整理自官方公開資料，只呈現數字與變化，不做多空判斷。",
            body='<div id="market"></div>', kind="market"),
        "/market/inst/": dict(
            title=f"外資、投信買賣超排行｜近 5、10、20 日{i_tag}",
            h1="外資、投信買賣超排行",
            desc="上市櫃普通股外資、投信近 5、10、20 個交易日買超與賣超金額排行，以及外資、投信同步買超（賣超）個股，"
                 "整理自證交所、櫃買中心三大法人買賣超資料。",
            sub="上市櫃普通股的外資、投信買賣超排行。只是資料整理，不代表推薦或後續漲跌。",
            body='<div id="inst"></div>', kind="inst"),
    }
    for x in pm["indices"]:
        name, dd = x["name"], x.get("date") or d
        tag = f"（{dd}）" if dd else ""
        pages[f"/market/{x['slug']}/"] = dict(
            title=f"{name}走勢與關鍵價位｜K 線、均線、成交量{tag}",
            h1=f"{name}",
            desc=f"{name}近一年 K 線、10／20／60 日均線與成交量，關鍵價位（均線、近期高低點）與近 20 個交易日行情，"
                 "整理自證交所、櫃買中心公開資料。",
            sub=f"{name}的走勢與關鍵價位。只呈現數字，不做多空判斷。<a href=\"/market/\">‹ 回市場總覽</a>",
            body=f'<div id="index" data-sym="{html.escape(x["symbol"])}"></div>', kind="index", nav_current="/market/")
    for path, kw in pages.items():
        nav = site_nav(kw.pop("nav_current", path))
        f = out / path.strip("/") / "index.html"
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(_page(path=path, base=base_url, nav=nav, data_date=pi["date"] if kw["kind"] == "inst" else d, **kw),
                     encoding="utf-8")
    write_robots_sitemap(out, base_url, d or datetime.now().date().isoformat())
    return {"pages": list(pages), "data_date": d}
