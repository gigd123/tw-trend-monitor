"""產生靜態網站。

輸出結構（預設 site/）：
  index.html                     公開首頁：台股一週大事（calendar.py）
  calendar/、market/             公開頁（calendar.py、public_market.py）
  app/                           私人網站（web/app/ 的前端，由 Cloudflare Access 保護）
  app/data/market.json           市場總覽、市場環境、產業強弱
  app/data/stocks/index.json     搜尋清單 [[代號, 名稱, 市場, 產業], ...]
  app/data/stocks/<前兩碼>.json  個股分析（依代號前兩碼分片）

私人檔案一律放在 app/ 底下：Cloudflare Access 只需要保護 /app/。
"""

from __future__ import annotations

import json
import logging
import shutil
import sqlite3
from pathlib import Path

from .. import utc_now_iso
from . import analysis as A
from .calendar import build as build_calendar, site_url
from .public_market import build as build_public_market
from .chips import market_chips

log = logging.getLogger(__name__)

WEB_DIR = Path(__file__).resolve().parents[3] / "web"
INDEX_SYMBOLS = ["^GSPC", "^IXIC", "^SOX", "^DJI", "TAIEX", "TPEX"]


def _dump(path: Path, obj) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False, separators=(",", ":"), default=str),
                    encoding="utf-8")


def build(conn: sqlite3.Connection, out: Path, cfg: dict, progress=lambda *_: None) -> dict:
    out = Path(out)
    clean_output(out)
    shutil.copytree(WEB_DIR / "app", out / "app", dirs_exist_ok=True)

    indices = {}
    for sym in INDEX_SYMBOLS:
        try:
            indices[sym] = A.index_overview(conn, sym, cfg)
        except Exception as e:  # noqa: BLE001
            log.warning("指數 %s 無法分析：%s", sym, e)

    from ..sources.stocks import CODE_RE
    info = {r["symbol"]: dict(r) for r in conn.execute("SELECT * FROM stock_info")
            if CODE_RE.match(r["symbol"])}
    frames, metrics = {}, {}
    syms = sorted(info)
    for i, sym in enumerate(syms):
        if i % 200 == 0:
            progress(i, len(syms))
        df = A.frame(conn, sym, adjust=True)
        if len(df) < 25 or df["close"].iloc[-1] is None:
            continue
        frames[sym] = df
        metrics[sym] = A.stock_frame_metrics(df)
    latest = max((df.index[-1] for df in frames.values()), default=None)
    # 只保留最新交易日仍有交易的個股（已下市、暫停交易的不列入）
    if latest is not None:
        frames = {s: d for s, d in frames.items() if d.index[-1] == latest}
        metrics = {s: metrics[s] for s in frames}

    stocks_only = [m for s, m in metrics.items() if s[:4].isdigit() and not s.startswith("00")]
    breadth = {
        "n": len(stocks_only),
        "above_ma20": _share([m["above_ma20"] for m in stocks_only]),
        "above_ma60": _share([m["above_ma60"] for m in stocks_only]),
        "limit_up_5": sum(m["limit_up_5"] for m in stocks_only),
    }
    sectors = A.sector_table(metrics, info)
    breadth["strong_sectors"] = sum(1 for s in sectors if s["above_ma20"] >= 0.5)
    env = A.market_environment(conn, indices, breadth) if {"TAIEX", "TPEX"} <= indices.keys() else None
    by_ind = {s["industry"]: s for s in sectors}

    market = {"generated_at": utc_now_iso(),
              "data_date": indices.get("TAIEX", {}).get("date"),
              "environment": env, "indices": [indices[s] for s in INDEX_SYMBOLS if s in indices],
              "breadth": breadth, "sectors": sectors,
              "notes": ["短中長線判斷：每項 5 個條件，符合 4 項以上偏多、1 項以下偏空，其餘震盪。",
                        "價格轉弱程度（pw-v1）為已回測驗證的警示指標；個股進出場規則尚未回測驗證。",
                        "大盤籌碼儀表板（融資、借券、Put/Call 比、大額交易人）為參考資訊，尚未回測；分點、集保大戶資料目前沒有納入。",
                        "本頁為個人研究工具，不構成投資建議。"]}

    shards: dict[str, dict] = {}
    for i, (sym, df) in enumerate(frames.items()):
        try:
            a = A.stock_analysis(conn, sym, info.get(sym, {}), df, metrics[sym],
                                 by_ind.get((info.get(sym) or {}).get("industry")),
                                 env or {"state": "—", "note": ""}, cfg)
        except Exception as e:  # noqa: BLE001
            log.warning("個股 %s 分析失敗：%s", sym, e)
            continue
        shards.setdefault(sym[:2], {})[sym] = a
    all_a = [a for recs in shards.values() for a in recs.values()]
    assign_size(all_a)
    inst = inst_summary(conn, max(frames[s].index[-1] for s in frames).strftime("%Y-%m-%d")) if frames else {}
    for a in all_a:
        a["inst"] = inst.get(a["symbol"])
        if a["inst"] and a.get("capital_e"):
            a["inst"]["trust_pct_cap20"] = round(a["inst"]["trust_net20"] / (a["capital_e"] * 1e7), 5)
    market["strong"] = strong_stocks(all_a)
    market["trust"] = trust_favorites(all_a)
    try:
        market["chips"] = market_chips(conn, market["data_date"])
    except Exception as e:  # noqa: BLE001
        log.warning("大盤籌碼無法產生：%s", e)
        market["chips"] = None
    _dump(out / "app" / "data" / "market.json", market)
    _dump(out / "app" / "data" / "longterm.json", longterm(conn))
    inst_r = None
    if frames:
        by_sym = {a["symbol"]: a for a in all_a}
        inst_r = inst_rankings(conn, max(frames[s].index[-1] for s in frames).strftime("%Y-%m-%d"), by_sym)
        _dump(out / "app" / "data" / "inst.json", inst_r)
    _build_public(out, market, inst_r)
    for key, recs in shards.items():
        _dump(out / "app" / "data" / "stocks" / f"{key}.json", recs)
    index = [[s, info[s]["name"], info[s]["market"], info[s].get("industry") or ""]
             for k in sorted(shards) for s in sorted(shards[k])]
    _dump(out / "app" / "data" / "stocks" / "index.json", index)
    return {"indices": len(indices), "stocks": len(index), "shards": len(shards),
            "data_date": market["data_date"], "environment": env and env["state"]}


# 舊版把私人網站放在根目錄；網站根目錄現在是公開的，這些檔案若留著就會被公開
LEGACY_PRIVATE = ("data", "vendor", "app.js", "style.css", "index.html")


def clean_output(out: Path) -> None:
    """建置前清掉上一次的私人資料與舊版根目錄的私人檔案。"""
    if not out.exists():
        return
    for name in LEGACY_PRIVATE:
        p = out / name
        if p.is_dir():
            shutil.rmtree(p)
        elif p.exists():
            p.unlink()
    shutil.rmtree(out / "app" / "data", ignore_errors=True)


def _build_public(out: Path, market: dict, inst: dict | None) -> None:
    """公開頁（/market/、/calendar/）；失敗只記錄警告，不影響私人頁。"""
    try:
        pub = build_public_market(out, market, inst, site_url())
        log.info("公開市場頁：%s", "、".join(pub["pages"]))
    except Exception as e:  # noqa: BLE001
        log.warning("公開市場頁無法產生：%s", e)
    try:
        cal = build_calendar(out)
        log.info("財經行事曆：%d 個月份", len(cal["months"]))
    except Exception as e:  # noqa: BLE001
        log.warning("財經行事曆無法產生：%s", e)


def _share(xs) -> float | None:
    xs = [x for x in xs if x is not None]
    return round(sum(xs) / len(xs), 3) if xs else None


MIN_TURNOVER_E = 0.3     # 20 日平均成交金額（億元）下限


def _pct_rank(vals: list[float | None]) -> list[float]:
    xs = sorted(v for v in vals if v is not None)
    if not xs:
        return [0.0] * len(vals)
    import bisect
    return [0.0 if v is None else bisect.bisect_left(xs, v) / max(len(xs) - 1, 1) for v in vals]


SIZE_RANKS = ((50, "大型"), (150, "中型"))   # 市值排名：前 50 大型、51～150 中型、其餘小型


def _common(a: dict) -> bool:
    return a["symbol"][:4].isdigit() and not a["symbol"].startswith("00") and len(a["symbol"]) == 4


def assign_size(analyses: list[dict]) -> None:
    """市值（股本 ÷ 面額 10 元 × 收盤）排名分大中小型；只排普通股。"""
    caps = [(a["capital_e"] / 10 * a["close"], a) for a in analyses
            if _common(a) and a.get("capital_e") and a.get("close")]
    caps.sort(key=lambda x: -x[0])
    for i, (cap, a) in enumerate(caps, 1):
        a["mcap_e"], a["mcap_rank"] = round(cap, 1), i
        a["size"] = next((lab for n, lab in SIZE_RANKS if i <= n), "小型")


def inst_summary(conn: sqlite3.Connection, latest: str, n20: int = 20, n60: int = 60) -> dict:
    """個股近 20／60 個交易日投信、外資買賣超（張數、金額以當日收盤估算）。"""
    dates = [r[0] for r in conn.execute(
        "SELECT DISTINCT trade_date FROM inst_stock WHERE trade_date <= ? ORDER BY trade_date DESC LIMIT ?",
        (latest, n60))]
    if not dates or dates[0] != latest:
        return {}
    d20 = set(dates[:n20])
    rows = conn.execute(
        "SELECT i.symbol, i.trade_date, i.trust_net, i.foreign_net, p.close, p.volume "
        "FROM inst_stock i LEFT JOIN price_daily p ON p.symbol=i.symbol AND p.trade_date=i.trade_date "
        "WHERE i.trade_date BETWEEN ? AND ? ORDER BY i.symbol, i.trade_date DESC", (dates[-1], latest)).fetchall()
    out: dict[str, dict] = {}
    for r in rows:
        o = out.setdefault(r["symbol"], {"days": 0, "trust_days20": 0, "trust_net20": 0.0, "trust_amt20": 0.0,
                                         "trust_amt60": 0.0, "foreign_amt20": 0.0, "vol20": 0.0,
                                         "trust_streak": 0, "_streak_open": True})
        t, f, c = r["trust_net"] or 0, r["foreign_net"] or 0, r["close"] or 0
        o["days"] += 1
        o["trust_amt60"] += t * c
        if r["trade_date"] in d20:
            o["trust_days20"] += t > 0
            o["trust_net20"] += t
            o["trust_amt20"] += t * c
            o["foreign_amt20"] += f * c
            o["vol20"] += r["volume"] or 0
        # 連續買超天數：從最新一天往回數，中間缺資料（當天沒有買賣）就中斷
        if o["_streak_open"]:
            expect = dates[o["trust_streak"]] if o["trust_streak"] < len(dates) else None
            if r["trade_date"] == expect and t > 0:
                o["trust_streak"] += 1
            else:
                o["_streak_open"] = False
    res = {}
    for sym, o in out.items():
        res[sym] = {"trust_days20": o["trust_days20"], "trust_streak": o["trust_streak"],
                    "trust_net20": o["trust_net20"],
                    "trust_amt20_e": round(o["trust_amt20"] / 1e8, 2), "trust_amt60_e": round(o["trust_amt60"] / 1e8, 2),
                    "foreign_amt20_e": round(o["foreign_amt20"] / 1e8, 2),
                    "trust_vol_share20": round(o["trust_net20"] / o["vol20"], 4) if o["vol20"] else None,
                    "n_days": min(len(dates), n60)}
    return res


INST_WINDOWS = ((5, "一週"), (10, "10 日"), (20, "一個月"))
INST_WHO = (("foreign", "外資", "foreign_net"), ("trust", "投信", "trust_net"))


def inst_rankings(conn: sqlite3.Connection, latest: str, by_sym: dict[str, dict], n: int = 20) -> dict:
    """外資、投信在各區間的買超／賣超排行（金額以每日買賣超股數 × 當日收盤估算，只含普通股）。"""
    dates = [r[0] for r in conn.execute(
        "SELECT DISTINCT trade_date FROM inst_stock WHERE trade_date <= ? ORDER BY trade_date DESC LIMIT ?",
        (latest, max(w for w, _ in INST_WINDOWS)))]
    if not dates or dates[0] != latest:
        return {"date": None, "windows": []}
    rows = conn.execute(
        "SELECT i.symbol, i.trade_date, i.foreign_net, i.trust_net, p.close, p.volume "
        "FROM inst_stock i LEFT JOIN price_daily p ON p.symbol=i.symbol AND p.trade_date=i.trade_date "
        "WHERE i.trade_date BETWEEN ? AND ?", (dates[-1], latest)).fetchall()
    rank = {d: i for i, d in enumerate(dates)}          # 0 = 最新一天
    windows = []
    for w, label in INST_WINDOWS:
        if len(dates) < w:
            continue
        agg: dict[tuple[str, str], dict] = {}
        both: dict[str, dict] = {}       # 外資、投信同一天同方向的天數
        for r in rows:
            if rank[r["trade_date"]] >= w or r["symbol"] not in by_sym or not _common(by_sym[r["symbol"]]):
                continue
            f, t = r["foreign_net"] or 0, r["trust_net"] or 0
            o = both.setdefault(r["symbol"], {"buy_days": 0, "sell_days": 0})
            o["buy_days"] += f > 0 and t > 0
            o["sell_days"] += f < 0 and t < 0
            for key, _, col in INST_WHO:
                net = r[col] or 0
                o = agg.setdefault((key, r["symbol"]), {"shares": 0.0, "amt": 0.0, "buy_days": 0, "sell_days": 0, "vol": 0.0})
                o["shares"] += net
                o["amt"] += net * (r["close"] or 0)
                o["buy_days"] += net > 0
                o["sell_days"] += net < 0
                o["vol"] += r["volume"] or 0
        start = dates[w - 1]
        block = {"days": w, "label": label, "start": start, "end": latest}

        def item(sym, o):
            a = by_sym[sym]
            c = a.get("chart") or {}
            ts, cs = c.get("t") or [], c.get("c") or []
            chg = None
            if start in ts and cs:
                i = ts.index(start)
                if i > 0 and cs[i - 1]:
                    chg = round(cs[-1] / cs[i - 1] - 1, 4)   # 區間第一天之前的收盤到最新收盤
            return {"symbol": sym, "name": a["name"], "industry": a.get("industry"), "size": a.get("size"),
                    "amt_e": round(o["amt"] / 1e8, 2), "lots": round(o["shares"] / 1000),
                    "buy_days": o["buy_days"], "sell_days": o["sell_days"],
                    "vol_share": round(o["shares"] / o["vol"], 4) if o["vol"] else None,
                    "chg": chg, "close": a.get("close"),
                    "trend": {k: a["trend"][k]["label"] for k in ("short", "mid", "long")}}

        for key, name, _ in INST_WHO:
            xs = [(sym, o) for (k, sym), o in agg.items() if k == key and o["amt"]]
            buys = sorted((x for x in xs if x[1]["amt"] > 0), key=lambda x: -x[1]["amt"])[:n]
            sells = sorted((x for x in xs if x[1]["amt"] < 0), key=lambda x: x[1]["amt"])[:n]
            block[key] = {"name": name, "buy": [item(*x) for x in buys], "sell": [item(*x) for x in sells],
                          "total_e": round(sum(o["amt"] for _, o in xs) / 1e8, 1)}

        # 外資、投信區間累計同為買超（或同為賣超），依兩者合計金額排序
        def both_item(sym):
            fo, tr = agg[("foreign", sym)], agg[("trust", sym)]
            sm = {"amt": fo["amt"] + tr["amt"], "shares": fo["shares"] + tr["shares"], "vol": fo["vol"],
                  "buy_days": both[sym]["buy_days"], "sell_days": both[sym]["sell_days"]}
            return {**item(sym, sm), "foreign_e": round(fo["amt"] / 1e8, 2), "trust_e": round(tr["amt"] / 1e8, 2),
                    "foreign_days": fo["buy_days"] if sm["amt"] > 0 else fo["sell_days"],
                    "trust_days": tr["buy_days"] if sm["amt"] > 0 else tr["sell_days"]}
        syms = [s for s in both if ("foreign", s) in agg]
        same_buy = [s for s in syms if agg[("foreign", s)]["amt"] > 0 and agg[("trust", s)]["amt"] > 0]
        same_sell = [s for s in syms if agg[("foreign", s)]["amt"] < 0 and agg[("trust", s)]["amt"] < 0]
        tot = lambda s: agg[("foreign", s)]["amt"] + agg[("trust", s)]["amt"]  # noqa: E731
        block["both"] = {"name": "外資＋投信", "count_buy": len(same_buy), "count_sell": len(same_sell),
                         "buy": [both_item(s) for s in sorted(same_buy, key=lambda s: -tot(s))[:n]],
                         "sell": [both_item(s) for s in sorted(same_sell, key=tot)[:n]]}
        windows.append(block)
    return {"date": latest, "windows": windows, "generated_at": utc_now_iso()}


TRUST_MIN_DAYS = 10    # 近 20 日至少 10 天買超才算「常買」


def trust_favorites(analyses: list[dict], n: int = 20) -> dict:
    """投信近 20 個交易日常買的個股：買超天數多、且累計為買超。"""
    pool = [a for a in analyses if _common(a) and a.get("inst")
            and a["inst"]["trust_days20"] >= TRUST_MIN_DAYS and a["inst"]["trust_amt20_e"] > 0]
    pool.sort(key=lambda a: (-a["inst"]["trust_days20"], -a["inst"]["trust_amt20_e"]))
    n_days = max((a["inst"]["n_days"] for a in analyses if a.get("inst")), default=0)
    items = [{"symbol": a["symbol"], "name": a["name"], "industry": a["industry"],
              "sector_tier": (a.get("sector") or {}).get("tier"), "size": a.get("size"),
              "mcap_e": a.get("mcap_e"), "close": a["close"], "chg20": a["chg20"], "chg60": a["chg60"],
              "trend": {k: a["trend"][k]["label"] for k in ("short", "mid", "long")}, **a["inst"]}
             for a in pool[:n]]
    return {"criteria": f"近 20 個交易日投信買超 ≥ {TRUST_MIN_DAYS} 天，且 20 日累計為買超；依買超天數、再依金額排序",
            "count": len(pool), "n_days": n_days, "items": items}


def strong_stocks(analyses: list[dict], n: int = 10) -> dict:
    """短中長線都偏多、所屬產業為主流候選的強勢股；不足 n 檔時以「接近條件」補足並標示。"""
    pool = [a for a in analyses
            if a["symbol"][:4].isdigit() and not a["symbol"].startswith("00")
            and (a.get("turnover20_e") or 0) >= MIN_TURNOVER_E and a.get("sector")]
    r60 = _pct_rank([a.get("chg60") for a in pool])
    r20 = _pct_rank([a.get("chg20") for a in pool])
    def yes(a):
        tot = ok = 0
        for k in ("short", "mid", "long"):
            for r in a["trend"][k]["reasons"]:
                if r["ok"] is not None:
                    tot += 1
                    ok += r["ok"]
        return ok / tot if tot else 0
    scored = []
    for a, x60, x20 in zip(pool, r60, r20):
        t = a["trend"]
        strict = (t["short"]["label"] == t["mid"]["label"] == t["long"]["label"] == "偏多"
                  and a["sector"]["tier"] == "主流候選")
        near = (t["short"]["label"] == "偏多" and t["mid"]["label"] == "偏多"
                and t["long"]["label"] in ("偏多", "震盪") and a["sector"]["tier"] != "弱勢")
        if not (strict or near):
            continue
        score = 0.4 * x60 + 0.3 * x20 + 0.3 * yes(a)
        scored.append((strict, round(score, 4), a))
    scored.sort(key=lambda x: (-x[0], -x[1]))
    items = []
    for strict, score, a in scored[:n]:
        items.append({
            "symbol": a["symbol"], "name": a["name"], "market": a["market"], "industry": a["industry"],
            "sector_rank": a["sector"]["rank"], "sector_tier": a["sector"]["tier"],
            "close": a["close"], "chg1": a["chg1"], "chg5": a["chg5"], "chg20": a["chg20"], "chg60": a["chg60"],
            "dd252": a["dd252"], "turnover20_e": a["turnover20_e"], "weakness": a["weakness"]["label"],
            "trend": {k: a["trend"][k]["label"] for k in ("short", "mid", "long")},
            "patterns": [p["name"] for p in a.get("patterns", [])], "score": score, "strict": strict,
            "size": a.get("size"), "mcap_e": a.get("mcap_e"), "inst": a.get("inst")})
    return {"criteria": ["短線、中線、長線都偏多", "所屬產業為主流候選（產業強弱前 1/4）",
                         f"20 日平均成交金額 ≥ {MIN_TURNOVER_E} 億", "不含 ETF"],
            "near_criteria": "接近條件：短線、中線偏多，長線偏多或震盪，產業不是弱勢",
            "ranking": "排序：60 日報酬百分位 40%＋20 日報酬百分位 30%＋短中長線條件符合比例 30%",
            "strict_count": sum(1 for s in scored if s[0]), "items": items}


def longterm(conn: sqlite3.Connection) -> dict:
    from .wave import business_page, wave_page
    out = {"generated_at": utc_now_iso()}
    try:
        out["wave"] = wave_page(A.frame(conn, "TAIEX", adjust=False))
    except Exception as e:  # noqa: BLE001
        log.warning("波浪頁失敗：%s", e)
        out["wave"] = None
    try:
        out["pe_river"] = pe_river(conn, A.frame(conn, "TAIEX", adjust=False))
    except Exception as e:  # noqa: BLE001
        log.warning("本益比河流圖失敗：%s", e)
        out["pe_river"] = {"items": []}
    try:
        out["business"] = business_page(conn)
    except Exception as e:  # noqa: BLE001
        log.warning("景氣燈號失敗：%s", e)
        out["business"] = {"items": []}
    return out


PE_BANDS = (10, 14, 18, 22, 26, 30)


def pe_river(conn: sqlite3.Connection, taiex: "pd.DataFrame") -> dict:
    """本益比河流圖：每月最後交易日的大盤本益比與隱含 EPS；河流線＝EPS × 倍數。"""
    rows = [dict(r) for r in conn.execute("SELECT trade_date, pe, eps, taiex FROM market_valuation ORDER BY trade_date")]
    if not rows:
        return {"items": []}
    last = rows[-1]
    close = float(taiex["close"].iloc[-1]) if len(taiex) else last["taiex"]
    date_close = taiex.index[-1].strftime("%Y-%m-%d") if len(taiex) else last["trade_date"]
    pe_now = close / last["eps"]
    hist = sorted(r["pe"] for r in rows)
    pct = sum(1 for x in hist if x <= pe_now) / len(hist)
    items = [{"t": r["trade_date"], "c": r["taiex"], "pe": r["pe"], "eps": r["eps"],
              "bands": [round(r["eps"] * m) for m in PE_BANDS]} for r in rows]
    if date_close > last["trade_date"]:
        items.append({"t": date_close, "c": close, "pe": round(pe_now, 2), "eps": last["eps"],
                      "bands": [round(last["eps"] * m) for m in PE_BANDS]})
    return {"items": items, "multiples": list(PE_BANDS), "date": date_close, "close": round(close, 2),
            "eps": last["eps"], "eps_date": last["trade_date"], "pe": round(pe_now, 2),
            "pe_pct": round(pct, 3), "pe_median": hist[len(hist) // 2], "pe_min": hist[0], "pe_max": hist[-1],
            "since": rows[0]["trade_date"],
            "levels": [{"m": m, "price": round(last["eps"] * m), "dist": round(last["eps"] * m / close - 1, 4)}
                       for m in PE_BANDS]}
