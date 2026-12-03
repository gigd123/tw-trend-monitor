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
    _dump(out / "data" / "market.json", market)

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
