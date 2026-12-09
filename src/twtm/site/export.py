"""產生靜態網站：web/ 的前端檔案 ＋ data/ 下的 JSON。

輸出結構（預設 site/）：
  index.html, app.js, style.css, vendor/...
  data/market.json           市場總覽、市場環境、產業強弱
  data/stocks/index.json     搜尋清單 [[代號, 名稱, 市場, 產業], ...]
  data/stocks/<前兩碼>.json  個股分析（依代號前兩碼分片）
"""

from __future__ import annotations

import json
import logging
import shutil
import sqlite3
from pathlib import Path

from .. import utc_now_iso
from . import analysis as A

log = logging.getLogger(__name__)

WEB_DIR = Path(__file__).resolve().parents[3] / "web"
INDEX_SYMBOLS = ["^GSPC", "^IXIC", "^SOX", "^DJI", "TAIEX", "TPEX"]


def _dump(path: Path, obj) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False, separators=(",", ":"), default=str),
                    encoding="utf-8")


def build(conn: sqlite3.Connection, out: Path, cfg: dict, progress=lambda *_: None) -> dict:
    out = Path(out)
    if out.exists():
        shutil.rmtree(out / "data", ignore_errors=True)
    shutil.copytree(WEB_DIR, out, dirs_exist_ok=True)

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
                        "大戶籌碼、大單資料目前沒有納入。",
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
    market["strong"] = strong_stocks([a for recs in shards.values() for a in recs.values()])
    _dump(out / "data" / "market.json", market)
    _dump(out / "data" / "longterm.json", longterm(conn))
    for key, recs in shards.items():
        _dump(out / "data" / "stocks" / f"{key}.json", recs)
    index = [[s, info[s]["name"], info[s]["market"], info[s].get("industry") or ""]
             for k in sorted(shards) for s in sorted(shards[k])]
    _dump(out / "data" / "stocks" / "index.json", index)
    return {"indices": len(indices), "stocks": len(index), "shards": len(shards),
            "data_date": market["data_date"], "environment": env and env["state"]}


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
            "patterns": [p["name"] for p in a.get("patterns", [])], "score": score, "strict": strict})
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
        out["business"] = business_page(conn)
    except Exception as e:  # noqa: BLE001
        log.warning("景氣燈號失敗：%s", e)
        out["business"] = {"items": []}
    return out
