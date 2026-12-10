"""網站用的分析：市場總覽、市場環境、產業強弱、個股分析。

短中長線規則（指數與個股共用），每項 5 個條件：
- 符合 >= 4 → 偏多；<= 1 → 偏空；其餘 → 震盪
- 資料不足的條件不計入，門檻依可用條件數等比例調整

個股的進出場規則依「主流動能波段交易」策略（docs/strategy-momentum-swing.md），
**尚未經過回測驗證**。
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass

import numpy as np
import pandas as pd

from ..metrics.futures import positions
from ..metrics.prices import load_bars
from ..risk.levels import LABELS as PW_LABELS
from ..risk.levels import price_weakness

INDEX_NAMES = {
    "^GSPC": "S&P 500", "^IXIC": "Nasdaq 綜合", "^SOX": "費城半導體", "^DJI": "道瓊工業",
    "TAIEX": "台股加權", "TPEX": "櫃買指數",
}


def frame(conn: sqlite3.Connection, symbol: str, adjust: bool = True) -> pd.DataFrame:
    bars = load_bars(conn, symbol, adjust=adjust)
    if not bars:
        return pd.DataFrame()
    df = pd.DataFrame([b.__dict__ for b in bars])
    df["trade_date"] = pd.to_datetime(df["trade_date"])
    df = df.set_index("trade_date").dropna(subset=["close"])
    for col in ("open", "high", "low"):
        df[col] = df[col].fillna(df["close"])
    c = df["close"]
    for n in (5, 10, 20, 60, 120, 240):
        df[f"ma{n}"] = c.rolling(n, min_periods=n).mean()
    prev = c.shift(1)
    tr = pd.concat([df["high"] - df["low"], (df["high"] - prev).abs(), (df["low"] - prev).abs()],
                   axis=1).max(axis=1)
    df["atr"] = tr.rolling(14, min_periods=14).mean()
    sar, up = parabolic_sar(df)
    df["sar"], df["sar_up"] = sar, up
    df.attrs["sar_next"], df.attrs["sar_next_up"] = sar.attrs.get("next"), sar.attrs.get("next_up")
    return df


SAR_AF0, SAR_STEP, SAR_MAX = 0.02, 0.02, 0.2


def parabolic_sar(df: pd.DataFrame, af0: float = SAR_AF0, step: float = SAR_STEP,
                  af_max: float = SAR_MAX) -> tuple[pd.Series, pd.Series]:
    """Wilder 拋物線轉向指標。sar[t] 是第 t 日適用的停損反轉價（第 t−1 日收盤後算出）。

    - 起始：第 2 根收盤高於第 1 根視為多頭，SAR 取第 1 根最低價（空頭取最高價），EP 取第 1 根極值。
    - 每日：SAR ＋ AF ×（EP − SAR）；多頭不得高於前兩日最低價（空頭不得低於前兩日最高價）。
    - 創新極值時 AF 加 0.02，最高 0.2；盤中穿越 SAR 即反轉，新 SAR ＝ 原 EP。
    """
    n = len(df)
    sar = np.full(n, np.nan)
    up_arr = np.full(n, np.nan)
    if n < 3:
        return pd.Series(sar, index=df.index), pd.Series(up_arr, index=df.index)
    h, l, c = df["high"].to_numpy(float), df["low"].to_numpy(float), df["close"].to_numpy(float)
    up = c[1] >= c[0]
    s_ = l[0] if up else h[0]
    ep = h[0] if up else l[0]
    af = af0
    for t in range(1, n):
        s_ = s_ + af * (ep - s_)
        if up:
            s_ = min(s_, l[t - 1], l[t - 2] if t >= 2 else l[t - 1])
            if l[t] <= s_:                          # 反轉為空頭
                sar[t], up_arr[t] = s_, 1.0         # 當日以原本多頭 SAR 出場
                up, s_, ep, af = False, ep, l[t], af0
                continue
            sar[t], up_arr[t] = s_, 1.0
            if h[t] > ep:
                ep, af = h[t], min(af + step, af_max)
        else:
            s_ = max(s_, h[t - 1], h[t - 2] if t >= 2 else h[t - 1])
            if h[t] >= s_:                          # 反轉為多頭
                sar[t], up_arr[t] = s_, 0.0
                up, s_, ep, af = True, ep, h[t], af0
                continue
            sar[t], up_arr[t] = s_, 0.0
            if l[t] < ep:
                ep, af = l[t], min(af + step, af_max)
    # 最後一日收盤後的狀態（明天適用的 SAR）
    nxt = s_ + af * (ep - s_)
    nxt = min(nxt, l[-1], l[-2]) if up else max(nxt, h[-1], h[-2])
    sar_s = pd.Series(sar, index=df.index)
    sar_s.attrs["next"], sar_s.attrs["next_up"] = float(nxt), bool(up)
    return sar_s, pd.Series(up_arr, index=df.index)


def sar_info(df: pd.DataFrame) -> dict | None:
    """目前 SAR 狀態：方向、明日適用的 SAR、最近一次翻轉日。"""
    if "sar" not in df or df["sar"].isna().all():
        return None
    up = bool(df.attrs.get("sar_next_up", df["sar"].attrs.get("next_up")))
    nxt = df.attrs.get("sar_next", df["sar"].attrs.get("next"))
    # 狀態序列：當日收盤後的方向（反轉當日即為新方向）
    state = []
    u = df["sar_up"].to_numpy()
    lows, highs, sars = df["low"].to_numpy(), df["high"].to_numpy(), df["sar"].to_numpy()
    for i in range(len(df)):
        if np.isnan(u[i]):
            state.append(None)
            continue
        flipped = (u[i] == 1 and lows[i] <= sars[i]) or (u[i] == 0 and highs[i] >= sars[i])
        state.append((u[i] == 1) != flipped)
    days = 0
    for v in reversed(state):
        if v != up:
            break
        days += 1
    since = df.index[-days].strftime("%Y-%m-%d") if 0 < days < len(df) else None
    return {"up": up, "next": None if nxt is None else round(nxt, 2), "days": days, "since": since,
            "dist": None if not nxt else round(float(df["close"].iloc[-1]) / nxt - 1, 4)}


# ---------------- 短中長線 ----------------

@dataclass
class Check:
    ok: bool | None      # None = 資料不足
    text: str


def _verdict(checks: list[Check]) -> dict:
    avail = [c for c in checks if c.ok is not None]
    n, yes = len(avail), sum(c.ok for c in avail)
    if n == 0:
        label = "資料不足"
    elif yes >= round(n * 0.8):
        label = "偏多"
    elif yes <= round(n * 0.2):
        label = "偏空"
    else:
        label = "震盪"
    return {"label": label, "score": f"{yes}/{n}",
            "reasons": [{"ok": c.ok, "text": c.text} for c in checks]}


def _gt(a, b) -> bool | None:
    return None if pd.isna(a) or pd.isna(b) else bool(a > b)


def _pct(a, b) -> str:
    return "—" if pd.isna(a) or pd.isna(b) or not b else f"{(a / b - 1) * 100:+.1f}%"


def trend(df: pd.DataFrame) -> dict:
    t = df.iloc[-1]
    c = t.close

    def back(col, n):
        return df[col].iloc[-1 - n] if len(df) > n else np.nan

    short = [
        Check(_gt(c, t.ma5), f"收盤 {'在' if _gt(c, t.ma5) else '跌破'} 5 日線（{_pct(c, t.ma5)}）"),
        Check(_gt(c, t.ma10), f"收盤相對 10 日線 {_pct(c, t.ma10)}"),
        Check(_gt(c, t.ma20), f"收盤相對 20 日線 {_pct(c, t.ma20)}"),
        Check(_gt(t.ma5, t.ma10), "5 日線" + ("在 10 日線之上" if _gt(t.ma5, t.ma10) else "在 10 日線之下")),
        Check(_gt(t.ma20, back("ma20", 5)), "20 日線" + ("上揚" if _gt(t.ma20, back("ma20", 5)) else "下彎")),
    ]
    lo60, hi60 = df["low"].iloc[-60:].min(), df["high"].iloc[-60:].max()
    r20 = c / back("close", 20) - 1 if len(df) > 20 else np.nan
    mid = [
        Check(_gt(c, t.ma60), f"收盤相對季線（60 日）{_pct(c, t.ma60)}"),
        Check(_gt(t.ma20, t.ma60), "20 日線" + ("在季線之上" if _gt(t.ma20, t.ma60) else "在季線之下")),
        Check(_gt(t.ma60, back("ma60", 10)), "季線" + ("上揚" if _gt(t.ma60, back("ma60", 10)) else "下彎")),
        Check(None if pd.isna(r20) else bool(r20 > 0), f"20 日報酬 {'—' if pd.isna(r20) else f'{r20 * 100:+.1f}%'}"),
        Check(_gt(c, (lo60 + hi60) / 2), "收盤" + ("在" if _gt(c, (lo60 + hi60) / 2) else "低於") + " 60 日高低區間中線"),
    ]
    hi252 = df["high"].iloc[-252:].max()
    dd = c / hi252 - 1
    long_ = [
        Check(_gt(c, t.ma120), f"收盤相對半年線（120 日）{_pct(c, t.ma120)}"),
        Check(_gt(c, t.ma240), f"收盤相對年線（240 日）{_pct(c, t.ma240)}"),
        Check(_gt(t.ma120, back("ma120", 20)), "半年線" + ("上揚" if _gt(t.ma120, back("ma120", 20)) else "下彎")),
        Check(_gt(t.ma240, back("ma240", 20)), "年線" + ("上揚" if _gt(t.ma240, back("ma240", 20)) else "下彎")),
        Check(None if len(df) < 120 else bool(dd > -0.2), f"距一年高點 {dd * 100:+.1f}%（−20% 以上視為空頭）"),
    ]
    return {"short": _verdict(short), "mid": _verdict(mid), "long": _verdict(long_)}


def weakness(df: pd.DataFrame, cfg: dict) -> dict:
    lv = price_weakness(df, cfg)
    last = lv.iloc[-1]
    hist = lv["level"]
    streak = 0
    for v in reversed(hist.tolist()):
        if pd.isna(v) or v != last["level"]:
            break
        streak += 1
    return {"level": None if pd.isna(last["level"]) else int(last["level"]),
            "label": last["label"], "days": streak,
            "states": {"A": bool(last["A"]), "B": bool(last["B"]), "C": bool(last["C"])}}


def chart(df: pd.DataFrame, n: int) -> dict:
    d = df.iloc[-n:]
    r = lambda s: [None if pd.isna(v) else round(float(v), 2) for v in s]  # noqa: E731
    return {"t": [x.strftime("%Y-%m-%d") for x in d.index], "o": r(d.open), "h": r(d.high),
            "l": r(d.low), "c": r(d.close),
            "v": [None if pd.isna(v) else int(v) for v in d.volume] if "volume" in d else [],
            "ma10": r(d.ma10), "ma20": r(d.ma20), "ma60": r(d.ma60),
            "sar": r(d.sar) if "sar" in d else [],
            "sar_up": [None if pd.isna(v) else int(v) for v in d.sar_up] if "sar_up" in d else []}


def summary(df: pd.DataFrame) -> dict:
    c = df["close"]
    ret = lambda n: None if len(c) <= n else round(float(c.iloc[-1] / c.iloc[-1 - n] - 1), 4)  # noqa: E731
    return {"date": df.index[-1].strftime("%Y-%m-%d"), "close": round(float(c.iloc[-1]), 2),
            "chg1": ret(1), "chg5": ret(5), "chg20": ret(20), "chg60": ret(60),
            "dd252": round(float(c.iloc[-1] / df["high"].iloc[-252:].max() - 1), 4)}


def key_levels(df: pd.DataFrame) -> list[dict]:
    """詳細頁的關鍵價位：均線與高低點，含距收盤百分比。"""
    t = df.iloc[-1]
    rows = []
    names = {5: "5 日線", 10: "10 日線", 20: "20 日線（月線）", 60: "60 日線（季線）",
             120: "120 日線（半年線）", 240: "240 日線（年線）"}
    for n, label in names.items():
        v = t[f"ma{n}"]
        if pd.isna(v):
            continue
        back = 5 if n <= 20 else (10 if n == 60 else 20)
        prev = df[f"ma{n}"].iloc[-1 - back] if len(df) > back else np.nan
        rows.append({"label": label, "price": round(float(v), 2),
                     "dist": round(float(t.close / v - 1), 4),
                     "slope": None if pd.isna(prev) else ("上揚" if v > prev else "下彎")})
    for n, label in ((20, "20 日"), (60, "60 日"), (252, "一年")):
        hi, lo = df["high"].iloc[-n:].max(), df["low"].iloc[-n:].min()
        rows.append({"label": f"{label}最高", "price": round(float(hi), 2), "dist": round(float(t.close / hi - 1), 4)})
        if n != 252:
            rows.append({"label": f"{label}最低", "price": round(float(lo), 2), "dist": round(float(t.close / lo - 1), 4)})
    return rows


def recent_signals(conn: sqlite3.Connection, symbol: str, cfg: dict, days: int = 90) -> list[dict]:
    """signal_event 中目前版本的近期訊號（只有加權、櫃買有計算）。"""
    from ..signals import breakouts, gaps, ma
    labels = {v.id: v.label for mod in (gaps, ma, breakouts) for v in mod.variants(cfg)}
    versions = (cfg["gap"]["version"], cfg["ma"]["version"], cfg["breakout"]["version"])
    try:
        rows = conn.execute(
            "SELECT signal_date, signal_id, strength FROM signal_event WHERE symbol=? "
            "AND rule_version IN (?, ?, ?) AND signal_date >= date((SELECT MAX(signal_date) "
            "FROM signal_event WHERE symbol=?), ?) AND signal_id != 'V8_control' "
            "ORDER BY signal_date DESC, signal_id", (symbol, *versions, symbol, f"-{days} days")).fetchall()
    except sqlite3.OperationalError:
        return []
    return [{"date": r[0], "id": r[1], "label": labels.get(r[1], r[1]),
             "strength": None if r[2] is None else round(float(r[2]), 2)} for r in rows[:30]]


def index_overview(conn: sqlite3.Connection, symbol: str, cfg: dict) -> dict:
    df = frame(conn, symbol, adjust=False)
    return {"symbol": symbol, "name": INDEX_NAMES.get(symbol, symbol), **summary(df),
            "trend": trend(df), "weakness": weakness(df, cfg), "sar": sar_info(df), "chart": chart(df, 66),
            "chart_long": chart(df, 260), "levels": key_levels(df),
            "signals": recent_signals(conn, symbol, cfg) if symbol in ("TAIEX", "TPEX") else None}


# ---------------- 市場環境（策略第一階段） ----------------

def market_environment(conn: sqlite3.Connection, idx: dict, breadth: dict) -> dict:
    tw, otc = idx["TAIEX"], idx["TPEX"]
    reasons = []
    lv_tw, lv_otc = tw["weakness"]["level"] or 0, otc["weakness"]["level"] or 0
    reasons.append(f"加權價格轉弱程度：{tw['weakness']['label']}（已 {tw['weakness']['days']} 日）")
    reasons.append(f"櫃買價格轉弱程度：{otc['weakness']['label']}（已 {otc['weakness']['days']} 日）")
    reasons.append(f"加權短線{tw['trend']['short']['label']}、中線{tw['trend']['mid']['label']}、長線{tw['trend']['long']['label']}")
    fmt = lambda v: "—" if v is None else f"{v:.0%}"  # noqa: E731
    if breadth.get("above_ma20") is not None:
        reasons.append(f"上市櫃個股站上 20 日線比例 {fmt(breadth['above_ma20'])}、站上季線 {fmt(breadth.get('above_ma60'))}")
    ps = [p for p in positions(conn, "TX", start=(pd.Timestamp(tw["date"]) - pd.Timedelta(days=60)).strftime("%Y-%m-%d"))
          if p.complete]
    fut = None
    if len(ps) > 20:
        fut = {"date": ps[-1].trade_date, "net": ps[-1].foreign_net,
               "chg5": ps[-1].foreign_net - ps[-6].foreign_net,
               "chg20": ps[-1].foreign_net - ps[-21].foreign_net}
        reasons.append(f"外資台指期淨未平倉 {fut['net']:+,} 口（5 日 {fut['chg5']:+,}、20 日 {fut['chg20']:+,}）")
    strong_sectors = breadth.get("strong_sectors", 0)
    reasons.append(f"站上 20 日線比例過半的產業：{strong_sectors} 個")

    if lv_tw >= 2 or (lv_otc >= 2 and (breadth.get("above_ma20") or 0) < 0.35):
        state, note = "防禦模式", "大盤明顯轉弱：優先保護資產、保留現金，不建議新增部位。"
    elif lv_tw == 0 and tw["trend"]["short"]["label"] == "偏多" and tw["trend"]["mid"]["label"] != "偏空" \
            and (breadth.get("above_ma20") or 0) >= 0.55:
        state, note = "積極做多", "大盤趨勢向上、多數個股同步走強：可以正常尋找進場機會。"
    else:
        state, note = "選擇性做多", "大盤震盪或分歧：降低部位，只做最強勢族群中結構最好的個股。"
    return {"state": state, "note": note, "reasons": reasons, "futures": fut}


# ---------------- 全市場：個股基本計算、產業強弱 ----------------

LIMIT_UP = 0.095    # 漲幅 >= 9.5% 且收在最高 → 視為漲停（台股漲跌幅 10%）


def stock_frame_metrics(df: pd.DataFrame) -> dict:
    t = df.iloc[-1]
    c = df["close"]
    ret = c.pct_change()
    lu = (ret >= LIMIT_UP) & (df["close"] >= df["high"] - 1e-9)
    tv = df["turnover"] if "turnover" in df else pd.Series(np.nan, index=df.index)
    return {
        "above_ma20": _gt(t.close, t.ma20), "above_ma60": _gt(t.close, t.ma60),
        "ret5": float(c.iloc[-1] / c.iloc[-6] - 1) if len(c) > 5 else None,
        "ret20": float(c.iloc[-1] / c.iloc[-21] - 1) if len(c) > 20 else None,
        "limit_up_5": int(lu.iloc[-5:].sum()), "limit_up_60": int(lu.iloc[-60:].sum()),
        "limit_up_120": int(lu.iloc[-120:].sum()),
        "turnover20": float(tv.iloc[-20:].mean()) if tv.notna().any() else None,
        "vol_ratio": float(df["volume"].iloc[-5:].mean() / df["volume"].iloc[-20:].mean())
        if df["volume"].iloc[-20:].mean() else None,
    }


def sector_table(metrics: dict[str, dict], info: dict[str, dict]) -> list[dict]:
    rows: dict[str, list] = {}
    for sym, m in metrics.items():
        ind = (info.get(sym) or {}).get("industry")
        if not ind or not sym[:4].isdigit() or sym.startswith("00"):
            continue                       # ETF 不列入產業
        rows.setdefault(ind, []).append(m)
    out = []
    for ind, ms in rows.items():
        if len(ms) < 5:
            continue
        above20 = np.mean([m["above_ma20"] for m in ms if m["above_ma20"] is not None])
        above60 = np.mean([m["above_ma60"] for m in ms if m["above_ma60"] is not None])
        r5 = np.median([m["ret5"] for m in ms if m["ret5"] is not None])
        r20 = np.median([m["ret20"] for m in ms if m["ret20"] is not None])
        lu5 = sum(m["limit_up_5"] for m in ms)
        out.append({"industry": ind, "n": len(ms), "above_ma20": round(float(above20), 3),
                    "above_ma60": round(float(above60), 3), "ret5": round(float(r5), 4),
                    "ret20": round(float(r20), 4), "limit_up_5": lu5})
    # 綜合排名：站上 20 日線比例與 20 日報酬中位數
    for key in ("above_ma20", "ret20", "ret5"):
        ranked = sorted(out, key=lambda r: r[key])
        for i, r in enumerate(ranked):
            r[f"_rk_{key}"] = i / max(len(ranked) - 1, 1)
    for r in out:
        r["score"] = round((r.pop("_rk_above_ma20") * 0.4 + r.pop("_rk_ret20") * 0.4 + r.pop("_rk_ret5") * 0.2), 3)
    out.sort(key=lambda r: -r["score"])
    for i, r in enumerate(out):
        r["rank"] = i + 1
        r["tier"] = "主流候選" if i < max(3, len(out) // 4) else ("弱勢" if i >= len(out) - len(out) // 4 else "中性")
    return out


# ---------------- 個股：型態、支撐 ----------------

def find_patterns(df: pd.DataFrame, lookback: int = 10) -> list[dict]:
    """策略第四階段的三種進場型態（只看最近 lookback 日）。"""
    out = []
    n = len(df)
    vol20 = df["volume"].rolling(20, min_periods=20).mean().shift(1)
    hi20 = df["high"].rolling(20, min_periods=20).max().shift(1)
    lo20 = df["low"].rolling(20, min_periods=20).min().shift(1)
    for i in range(max(21, n - lookback), n):
        d, row = df.index[i], df.iloc[i]
        width = (hi20.iloc[i] - lo20.iloc[i]) / row.close if row.close else np.nan
        vr = row.volume / vol20.iloc[i] if vol20.iloc[i] else np.nan
        if row.close > hi20.iloc[i] and width <= 0.20 and vr >= 1.5:
            out.append({"type": "A", "name": "突破整理區", "date": d.strftime("%Y-%m-%d"),
                        "level": round(float(hi20.iloc[i]), 2),
                        "range_low": round(float(lo20.iloc[i]), 2),
                        "text": f"收盤突破前 20 日高點 {hi20.iloc[i]:.2f}（整理區寬度 {width:.0%}），量增 {vr:.1f} 倍"})
        prev_h = df["high"].iloc[i - 1]
        if row.low > prev_h and vr >= 1.5:
            filled = (df["low"].iloc[i + 1:] <= prev_h).any()
            out.append({"type": "B", "name": "向上跳空", "date": d.strftime("%Y-%m-%d"),
                        "level": round(float(prev_h), 2), "filled": bool(filled),
                        "text": f"向上跳空（缺口下緣 {prev_h:.2f}），量增 {vr:.1f} 倍，"
                                + ("缺口已回補" if filled else "缺口尚未回補")})
    # C 回測：過去 30 日內有突破／跳空，目前回到突破位或缺口附近、20 日線仍上揚、今日轉強
    t = df.iloc[-1]
    ma20_up = len(df) > 5 and t.ma20 > df["ma20"].iloc[-6]
    atr = t.atr if not pd.isna(t.atr) else t.close * 0.03
    anchors = [p for p in find_breakouts(df, 30)]
    for a in anchors:
        if abs(t.close - a["level"]) <= atr and t.close >= a["level"] * 0.98 and ma20_up \
                and t.close > df["close"].iloc[-2]:
            out.append({"type": "C", "name": "回測支撐", "date": df.index[-1].strftime("%Y-%m-%d"),
                        "level": a["level"],
                        "text": f"回測 {a['date']} 的{a['name']}位置 {a['level']:.2f}，20 日線上揚，今日轉強"})
            break
    return out


def find_breakouts(df: pd.DataFrame, lookback: int) -> list[dict]:
    pats = []
    vol20 = df["volume"].rolling(20, min_periods=20).mean().shift(1)
    hi20 = df["high"].rolling(20, min_periods=20).max().shift(1)
    n = len(df)
    for i in range(max(21, n - lookback), n - 1):
        row = df.iloc[i]
        vr = row.volume / vol20.iloc[i] if vol20.iloc[i] else 0
        if row.close > hi20.iloc[i] and vr >= 1.5:
            pats.append({"name": "突破", "date": df.index[i].strftime("%Y-%m-%d"), "level": round(float(hi20.iloc[i]), 2)})
        if row.low > df["high"].iloc[i - 1] and vr >= 1.5:
            pats.append({"name": "跳空缺口", "date": df.index[i].strftime("%Y-%m-%d"),
                         "level": round(float(df["high"].iloc[i - 1]), 2)})
    return pats[::-1]


def supports(df: pd.DataFrame) -> list[dict]:
    """目前價格以下的防守位置候選（給前端依買進價選擇）。"""
    t = df.iloc[-1]
    out = []
    # 未回補的向上跳空缺口（近 120 日）
    lows_after = df["low"][::-1].cummin()[::-1]      # 第 i 日（含）之後的最低
    n = len(df)
    for i in range(max(1, n - 120), n):
        prev_h = df["high"].iloc[i - 1]
        if df["low"].iloc[i] > prev_h:
            later_min = lows_after.iloc[i + 1] if i + 1 < n else np.inf
            if later_min > prev_h:
                out.append({"kind": "gap", "price": round(float(prev_h), 2),
                            "note": f"{df.index[i].strftime('%m/%d')} 向上跳空缺口下緣（未回補）"})
    # 均線
    for nma in (10, 20, 60):
        v = t[f"ma{nma}"]
        if not pd.isna(v):
            up = len(df) > 5 and v > df[f"ma{nma}"].iloc[-6]
            out.append({"kind": f"ma{nma}", "price": round(float(v), 2), "rising": bool(up),
                        "note": f"{nma} 日線（{'上揚' if up else '下彎'}）"})
    # 轉折低點（前後各 3 日最低），近 60 日
    lo = df["low"].to_numpy()
    for i in range(max(3, n - 60), n - 3):
        if lo[i] == lo[i - 3:i + 4].min():
            out.append({"kind": "swing", "price": round(float(lo[i]), 2),
                        "note": f"{df.index[i].strftime('%m/%d')} 轉折低點"})
    # 近期突破位
    for b in find_breakouts(df, 30)[:2]:
        out.append({"kind": "breakout", "price": b["level"], "note": f"{b['date'][5:]} {b['name']}位置"})
    out = [s for s in out if s["price"] > 0]
    out.sort(key=lambda s: -s["price"])
    return out


def stock_analysis(conn, symbol: str, info: dict, df: pd.DataFrame, m: dict, sector: dict | None,
                   env: dict, cfg: dict) -> dict:
    t = df.iloc[-1]
    cap = info.get("capital")
    cap_e = cap / 1e8 if cap else None
    size = None   # 由 export.assign_size 依市值排名填入
    turnover_e = m["turnover20"] / 1e8 if m["turnover20"] else None
    pats = find_patterns(df)
    w = weakness(df, cfg) if len(df) > 30 else {"level": None, "label": "—", "days": 0, "states": {}}
    tr = trend(df)
    checks = []
    checks.append({"stage": "市場環境", "ok": env["state"] != "防禦模式",
                   "text": f"{env['state']}：{env['note']}"})
    if sector:
        checks.append({"stage": "產業族群", "ok": sector["tier"] == "主流候選",
                       "text": f"{sector['industry']} 第 {sector['rank']} 名（{sector['tier']}），"
                               f"站上 20 日線比例 {sector['above_ma20']:.0%}"})
    else:
        checks.append({"stage": "產業族群", "ok": None, "text": "無產業資料（ETF 或資料缺漏）"})
    checks.append({"stage": "流動性", "ok": None if turnover_e is None else turnover_e >= 0.3,
                   "text": "—" if turnover_e is None else f"20 日平均成交金額 {turnover_e:.2f} 億"
                   + ("" if turnover_e >= 0.3 else "（偏低，進出不易）")})
    checks.append({"stage": "量能", "ok": None if m["vol_ratio"] is None else m["vol_ratio"] >= 1.2,
                   "text": "—" if m["vol_ratio"] is None else f"5 日均量為 20 日均量的 {m['vol_ratio']:.2f} 倍"})
    checks.append({"stage": "漲停基因", "ok": None if not m["limit_up_120"] else True,
                   "text": f"近 60 日漲停 {m['limit_up_60']} 次、近 120 日 {m['limit_up_120']} 次（僅供參考，不代表未來）"})
    checks.append({"stage": "進場型態", "ok": bool(pats),
                   "text": "；".join(p["text"] for p in pats) if pats else "近 10 日沒有突破、跳空或回測型態"})
    checks.append({"stage": "均線結構", "ok": tr["short"]["label"] == "偏多" and tr["mid"]["label"] != "偏空",
                   "text": f"短線{tr['short']['label']}、中線{tr['mid']['label']}、長線{tr['long']['label']}"})
    return {
        "symbol": symbol, "name": info.get("name", symbol), "market": info.get("market"),
        "industry": info.get("industry"), "capital_e": None if cap_e is None else round(cap_e, 2),
        "size": size, **summary(df), "atr": None if pd.isna(t.atr) else round(float(t.atr), 3),
        "turnover20_e": None if turnover_e is None else round(turnover_e, 3),
        "limit_up_60": m["limit_up_60"], "limit_up_120": m["limit_up_120"],
        "trend": tr, "weakness": w, "patterns": pats, "supports": supports(df),
        "checks": checks, "sector": sector, "sar": sar_info(df),
        "ma": {f"ma{n}": None if pd.isna(t[f"ma{n}"]) else round(float(t[f"ma{n}"]), 2) for n in (5, 10, 20, 60)},
        "ma10_rising": bool(len(df) > 5 and t.ma10 > df["ma10"].iloc[-6]),
        "ma20_rising": bool(len(df) > 5 and t.ma20 > df["ma20"].iloc[-6]),
        "last2_above_ma10": bool(len(df) > 2 and (df["close"].iloc[-2:] > df["ma10"].iloc[-2:]).all()),
        "chart": chart(df, 120),
    }
