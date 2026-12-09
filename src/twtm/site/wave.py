"""長線參考頁：波浪理論（自動轉折＋人工數浪標註）與景氣燈號。"""

from __future__ import annotations

import re
import sqlite3
import tomllib
from pathlib import Path

import pandas as pd

WAVE_FILE = Path(__file__).with_name("wave_count.toml")


def zigzag(df: pd.DataFrame, threshold: float) -> list[dict]:
    """反轉幅度 >= threshold 的轉折高低點（用最高、最低價）。"""
    piv, trend = [], None
    hi_i = lo_i = df.index[0]
    hi, lo = df["high"].iloc[0], df["low"].iloc[0]
    for d, r in df.iterrows():
        if r.high > hi:
            hi, hi_i = r.high, d
        if r.low < lo:
            lo, lo_i = r.low, d
        if trend != "down" and r.low <= hi * (1 - threshold):
            piv.append({"type": "H", "date": hi_i.strftime("%Y-%m-%d"), "price": round(float(hi), 2)})
            trend, lo, lo_i = "down", r.low, d
        elif trend != "up" and r.high >= lo * (1 + threshold):
            piv.append({"type": "L", "date": lo_i.strftime("%Y-%m-%d"), "price": round(float(lo), 2)})
            trend, hi, hi_i = "up", r.high, d
    for i, p in enumerate(piv):
        p["chg"] = None if i == 0 else round(p["price"] / piv[i - 1]["price"] - 1, 4)
    return piv


def weekly(df: pd.DataFrame) -> dict:
    w = df.resample("W-FRI").agg({"open": "first", "high": "max", "low": "min", "close": "last"}).dropna()
    r = lambda s: [round(float(v), 2) for v in s]  # noqa: E731
    # 以該週最後一個交易日當日期，標註時對得上
    last_day = df["close"].groupby(pd.Grouper(freq="W-FRI")).apply(lambda s: s.index.max()).dropna()
    return {"t": [d.strftime("%Y-%m-%d") for d in last_day.reindex(w.index)], "o": r(w.open),
            "h": r(w.high), "l": r(w.low), "c": r(w.close)}


_COND = re.compile(r"^\s*(close|low_since)\s*(<=|>=|<|>)\s*([0-9.]+)\s*$")
_OPS = {"<": lambda a, b: a < b, ">": lambda a, b: a > b, "<=": lambda a, b: a <= b, ">=": lambda a, b: a >= b}


def eval_when(expr: str, values: dict) -> bool:
    """只接受「變數 比較 數字」以 and 連接，不執行任意程式碼。"""
    for part in expr.split(" and "):
        m = _COND.match(part)
        if not m:
            raise ValueError(f"無法解析情境條件：{part!r}")
        var, op, num = m.groups()
        if not _OPS[op](values[var], float(num)):
            return False
    return True


def wave_page(df: pd.DataFrame, path: Path = WAVE_FILE) -> dict:
    with open(path, "rb") as f:
        cfg = tomllib.load(f)
    d = df.loc["2020-01-01":]
    major, minor = zigzag(d, 0.20), zigzag(d, 0.10)
    close = float(d["close"].iloc[-1])
    scen = []
    for s in cfg.get("scenarios", []):
        low_since = float(d.loc[s["since"]:, "close"].min()) if s.get("since") else close
        scen.append({"name": s["name"], "text": s["text"],
                     "active": eval_when(s["when"], {"close": close, "low_since": low_since})})
    fibs = []
    for fb in cfg.get("fib", []):
        span = fb["high"] - fb["low"]
        fibs.append({"name": fb["name"], "levels": [
            {"ratio": r, "price": round(fb["high"] - span * r, 0),
             "dist": round(close / (fb["high"] - span * r) - 1, 4)} for r in (0.382, 0.5, 0.618)]})
    levels = [{"price": lv["price"], "label": lv["label"], "dist": round(close / lv["price"] - 1, 4)}
              for lv in cfg.get("levels", [])]
    as_of = pd.Timestamp(cfg["as_of"])
    new_pivots = [p for p in minor if pd.Timestamp(p["date"]) > as_of]
    counts = []
    for key in cfg.get("count_order", ["primary", "alternate"]):
        c = cfg[key]
        valid = None
        if c.get("valid_when"):
            low_since = float(d.loc[c["since"]:, "close"].min()) if c.get("since") else close
            valid = eval_when(c["valid_when"], {"close": close, "low_since": low_since})
        counts.append({"key": key, "short": c.get("short", c["name"]), "name": c["name"], "text": c["text"],
                       "source": c.get("source", ""), "labels": c.get("labels", []),
                       "levels": [{"price": lv["price"], "label": lv["label"], "dist": round(close / lv["price"] - 1, 4)}
                                  for lv in c.get("levels", [])],
                       "valid": valid, "invalid_text": c.get("invalid_text", "")})
    return {
        "as_of": cfg["as_of"], "counts": counts, "summary": cfg.get("summary", ""), "date": d.index[-1].strftime("%Y-%m-%d"),
        "close": round(close, 2),
        "primary": {"name": cfg["primary"]["name"], "text": cfg["primary"]["text"],
                    "labels": cfg["primary"].get("labels", [])},
        "alternate": {"name": cfg["alternate"]["name"], "text": cfg["alternate"]["text"],
                      "labels": cfg["alternate"].get("labels", [])},
        "scenarios": scen, "levels": levels, "fib": fibs,
        "pivots_major": major, "pivots_minor": minor[-14:],
        "stale": bool(new_pivots), "new_pivots": new_pivots,
        "chart": weekly(df.loc["2022-01-01":]),
    }


# ---------------- 景氣燈號 ----------------

LIGHTS = [(38, "紅燈", "red"), (32, "黃紅燈", "orange"), (23, "綠燈", "green"),
          (17, "黃藍燈", "teal"), (9, "藍燈", "blue")]


def light_of(score: float) -> tuple[str, str]:
    """國發會景氣對策信號：45–38 紅燈、37–32 黃紅燈、31–23 綠燈、22–17 黃藍燈、16–9 藍燈。"""
    for lo, name, color in LIGHTS:
        if score >= lo:
            return name, color
    return "藍燈", "blue"


def business_page(conn: sqlite3.Connection, months: int = 36) -> dict:
    rows = conn.execute(
        "SELECT month, value, source, fetched_at FROM macro_monthly WHERE series='ndc_signal_score' "
        "ORDER BY month DESC LIMIT ?", (months,)).fetchall()
    lead = dict(conn.execute("SELECT month, value FROM macro_monthly WHERE series='ndc_leading_index'").fetchall())
    lead_nt = dict(conn.execute("SELECT month, value FROM macro_monthly WHERE series='ndc_leading_notrend'").fetchall())
    items = []
    for r in reversed(rows):
        name, color = light_of(r[1])
        items.append({"month": r[0], "score": r[1], "light": name, "color": color,
                      "leading": lead.get(r[0]), "leading_notrend": lead_nt.get(r[0])})
    return {"items": items, "source": rows[0][2] if rows else None,
            "updated": rows[0][3] if rows else None}
