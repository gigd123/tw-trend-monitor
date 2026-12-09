"""swing-v1：強勢股短線進出＋依市場環境調整持股比例（規則見 docs/research/swing-v1.md）。

規則在執行前已登記；本模組只實作該文件，不做參數最佳化。
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from ..risk.levels import price_weakness
from ..site import analysis as A
from ..sources.stocks import CODE_RE

START = "2025-09-15"
DATA_END = "2026-12-03"
WARMUP = 60
MIN_TURNOVER = 0.3e8
SLOTS = {"積極做多": 5, "選擇性做多": 3, "防禦模式": 1}
EXPOSURE = {"積極做多": 1.0, "選擇性做多": 0.6, "防禦模式": 0.2}
WEIGHT = 0.2
LIMIT_UP = 1.095
COSTS = {"0.4%": (0.0005, 0.0005 + 0.003), "0.6%": (0.001425, 0.001425 + 0.003)}


# ---------------- 資料 ----------------

@dataclass
class Panel:
    dates: pd.DatetimeIndex
    o: pd.DataFrame
    h: pd.DataFrame
    l: pd.DataFrame
    c: pd.DataFrame
    tv: pd.DataFrame
    industry: dict[str, str]


def load_panel(conn: sqlite3.Connection, start: str = START, end: str = DATA_END) -> Panel:
    tw = A.frame(conn, "TAIEX", adjust=False).loc[start:end]
    dates = tw.index
    info = {r["symbol"]: r["industry"] for r in conn.execute("SELECT symbol, industry FROM stock_info")
            if CODE_RE.match(r["symbol"]) and len(r["symbol"]) == 4 and r["symbol"][0] != "0"}
    cols: dict[str, dict[str, pd.Series]] = {k: {} for k in ("open", "high", "low", "close", "turnover")}
    for sym in sorted(info):
        df = A.frame(conn, sym, adjust=True)
        if df.empty:
            continue
        df = df.loc[start:end]
        if len(df) < 25:
            continue
        for k in cols:
            cols[k][sym] = df[k]
    w = {k: pd.DataFrame(v).reindex(dates) for k, v in cols.items()}
    return Panel(dates, w["open"], w["high"], w["low"], w["close"], w["turnover"],
                 {s: info[s] for s in w["close"].columns})


# ---------------- 指標（與 site.analysis.trend／sector_table 同一套定義的向量版）----------------

def _verdict_bull(conds: list[pd.DataFrame]) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """回傳（偏多、偏空、符合數/可用數）。偏多＝符合 ≥ round(0.8n)，偏空＝符合 ≤ round(0.2n)。"""
    avail = sum(x.notna().astype(int) for x in conds)
    yes = sum(x.fillna(0).astype(float) for x in conds)
    need_bull = (avail * 0.8).round()
    need_bear = (avail * 0.2).round()
    bull = (avail > 0) & (yes >= need_bull)
    bear = (avail > 0) & (yes <= need_bear)
    return bull, bear, yes / avail.where(avail > 0)


def _gt(a: pd.DataFrame, b: pd.DataFrame) -> pd.DataFrame:
    out = (a > b).astype(float)
    return out.where(a.notna() & b.notna())


def trend_frames(c: pd.DataFrame, h: pd.DataFrame, l: pd.DataFrame) -> dict:
    ma = {n: c.rolling(n, min_periods=n).mean() for n in (5, 10, 20, 60)}
    short = [_gt(c, ma[5]), _gt(c, ma[10]), _gt(c, ma[20]), _gt(ma[5], ma[10]), _gt(ma[20], ma[20].shift(5))]
    r20 = c / c.shift(20) - 1
    mid60 = (l.rolling(60, min_periods=1).min() + h.rolling(60, min_periods=1).max()) / 2
    mid = [_gt(c, ma[60]), _gt(ma[20], ma[60]), _gt(ma[60], ma[60].shift(10)),
           (r20 > 0).astype(float).where(r20.notna()), _gt(c, mid60)]
    s_bull, s_bear, _ = _verdict_bull(short)
    m_bull, m_bear, _ = _verdict_bull(mid)
    _, _, ratio10 = _verdict_bull(short + mid)
    return {"ma": ma, "short_bull": s_bull, "short_bear": s_bear, "mid_bull": m_bull, "mid_bear": m_bear,
            "ratio10": ratio10}


def sector_tiers(p: Panel, ma20: pd.DataFrame) -> pd.DataFrame:
    """每日產業強弱，回傳個股所屬產業是否為主流候選（bool DataFrame）。"""
    above = _gt(p.c, ma20)
    r20 = p.c / p.c.shift(20) - 1
    r5 = p.c / p.c.shift(5) - 1
    ind = pd.Series(p.industry)
    groups = {k: list(v) for k, v in ind.groupby(ind).groups.items() if k}
    main = pd.DataFrame(False, index=p.dates, columns=p.c.columns)
    has = p.c.notna()
    for d in p.dates:
        rows = []
        hrow = has.loc[d]
        for name, all_syms in groups.items():
            syms = [s for s in all_syms if hrow[s]]
            if len(syms) < 5:
                continue
            a = above.loc[d, syms].dropna()
            x20 = r20.loc[d, syms].dropna()
            x5 = r5.loc[d, syms].dropna()
            if a.empty or x20.empty or x5.empty:
                continue
            rows.append((name, a.mean(), x20.median(), x5.median(), syms))
        if not rows:
            continue
        df = pd.DataFrame(rows, columns=["ind", "a", "r20", "r5", "syms"])
        n = len(df)
        rk = lambda col: (df[col].rank(method="first") - 1) / max(n - 1, 1)  # noqa: E731
        df["score"] = rk("a") * 0.4 + rk("r20") * 0.4 + rk("r5") * 0.2
        top = df.sort_values("score", ascending=False).head(max(3, n // 4))
        for syms in top["syms"]:
            main.loc[d, syms] = True
    return main


def environment(conn: sqlite3.Connection, p: Panel, ma20: pd.DataFrame, cfg: dict) -> pd.Series:
    tw = A.frame(conn, "TAIEX", adjust=False)
    otc = A.frame(conn, "TPEX", adjust=False)
    lv_tw = price_weakness(tw, cfg)["level"].astype("float").fillna(0).reindex(p.dates).fillna(0)
    lv_otc = price_weakness(otc, cfg)["level"].astype("float").fillna(0).reindex(p.dates).fillna(0)
    t = trend_frames(tw[["close"]], tw[["high"]].set_axis(["close"], axis=1), tw[["low"]].set_axis(["close"], axis=1))
    sb = t["short_bull"]["close"].reindex(p.dates).fillna(False)
    mbear = t["mid_bear"]["close"].reindex(p.dates).fillna(False)
    above = _gt(p.c, ma20)
    breadth = above.mean(axis=1, skipna=True)
    state = pd.Series("選擇性做多", index=p.dates)
    defense = (lv_tw >= 2) | ((lv_otc >= 2) & (breadth < 0.35))
    attack = (lv_tw == 0) & sb & ~mbear & (breadth >= 0.55)
    state[attack] = "積極做多"
    state[defense] = "防禦模式"
    return state


def signals(conn: sqlite3.Connection, p: Panel, cfg: dict) -> dict:
    t = trend_frames(p.c, p.h, p.l)
    ma20 = t["ma"][20]
    main = sector_tiers(p, ma20)
    tv20 = p.tv.rolling(20, min_periods=10).mean()
    pool = (tv20 >= MIN_TURNOVER) & p.c.notna()
    pool &= pd.DataFrame({s: bool(p.industry.get(s)) for s in p.c.columns}, index=p.dates)
    chg60, chg20 = p.c / p.c.shift(60) - 1, p.c / p.c.shift(20) - 1

    def pct_rank(x: pd.DataFrame) -> pd.DataFrame:
        x = x.where(pool)
        n = x.notna().sum(axis=1)
        return (x.rank(axis=1, method="min") - 1).div((n - 1).clip(lower=1), axis=0)

    score = 0.4 * pct_rank(chg60).fillna(0) + 0.3 * pct_rank(chg20).fillna(0) + 0.3 * t["ratio10"].fillna(0)
    cand = pool & t["short_bull"] & t["mid_bull"] & main
    prev_c = p.c.shift(1)
    tr = pd.concat([p.h - p.l, (p.h - prev_c).abs(), (p.l - prev_c).abs()]).groupby(level=0).max()
    tr = tr.reindex(p.dates)
    atr = tr.rolling(14, min_periods=14).mean()
    return {"cand": cand, "score": score.where(cand), "atr": atr,
            "state": environment(conn, p, ma20, cfg), "tv20": tv20}


# ---------------- 模擬 ----------------

@dataclass
class Pos:
    sym: str
    entry: float
    day: int            # 買進的交易日序號
    atr: float
    shares: float
    cost: float         # 投入現金（含買進成本）
    proceeds: float = 0.0
    hi_close: float = 0.0
    half: bool = False
    stop: float = 0.0
    cost_left: float = 0.0

    def __post_init__(self):
        self.cost_left = self.cost


@dataclass
class Result:
    exit_rule: str
    cost: str
    equity: pd.Series
    trades: list[dict] = field(default_factory=list)     # 完整出場
    takes: list[dict] = field(default_factory=list)      # 每一次賣出（含部分）
    exposure: pd.Series | None = None


def simulate(p: Panel, sig: dict, exit_rule: str, cost: str = "0.4%") -> Result:
    buy_fee, sell_fee = COSTS[cost]
    O, H, L, C = (x.to_numpy() for x in (p.o, p.h, p.l, p.c))
    syms = list(p.c.columns)
    col = {s: i for i, s in enumerate(syms)}
    atr = sig["atr"].to_numpy()
    score = sig["score"]
    state = sig["state"]
    last_c = pd.DataFrame(C).ffill().to_numpy()
    cash, pos = 1.0, {}
    pend_sell: set[str] = set()
    pend_buy: list[str] = []
    no_rebuy: dict[str, int] = {}
    eq, expo = [], []
    res = Result(exit_rule, cost, pd.Series(dtype=float))
    start = WARMUP

    def sell(ps: Pos, frac: float, px: float, d: int, why: str):
        nonlocal cash
        sh = ps.shares * frac
        got = sh * px * (1 - sell_fee)
        basis = ps.cost_left * frac
        cash += got
        ps.shares -= sh
        ps.cost_left -= basis
        ps.proceeds += got
        res.takes.append({"date": p.dates[d], "sym": ps.sym, "why": why, "pnl": got - basis})
        if ps.shares <= 1e-12:
            ret = ps.proceeds / ps.cost - 1
            res.trades.append({"sym": ps.sym, "entry_date": p.dates[ps.day], "exit_date": p.dates[d],
                               "ret": ret, "days": d - ps.day + 1, "why": why})
            del pos[ps.sym]
            no_rebuy[ps.sym] = d

    for d in range(start, len(p.dates)):
        # ---- 開盤：執行前一日收盤的決定 ----
        for s in list(pend_sell):
            if s in pos:
                j = col[s]
                px = O[d, j] if not np.isnan(O[d, j]) else None
                if px is not None:
                    sell(pos[s], 1.0, px, d, "移動停損/降級")
                    pend_sell.discard(s)
        if pend_buy:
            equity_open = cash + sum(ps.shares * (O[d, col[s]] if not np.isnan(O[d, col[s]]) else last_c[d - 1, col[s]])
                                     for s, ps in pos.items())
            for s in pend_buy:
                j = col[s]
                o, pc = O[d, j], last_c[d - 1, j]
                if np.isnan(o) or o >= pc * LIMIT_UP or np.isnan(atr[d - 1, j]):
                    continue
                amt = min(equity_open * WEIGHT, cash)
                if amt <= 1e-6:
                    break
                sh = amt / (o * (1 + buy_fee))
                cash -= amt
                a = atr[d - 1, j]
                pos[s] = Pos(s, o, d, a, sh, amt, hi_close=o, stop=o - 2 * a)
        pend_buy = []

        # ---- 盤中：停損、停利 ----
        for s, ps in list(pos.items()):
            j = col[s]
            o, hi, lo = O[d, j], H[d, j], L[d, j]
            if np.isnan(o):
                continue
            if lo <= ps.stop:                               # 先停損（保守）
                sell(ps, 1.0, min(o, ps.stop) if ps.day != d else ps.stop, d,
                     "停損" if not ps.half else "保本出場")
                continue
            if exit_rule == "X1":
                tgt = ps.entry * 1.03
                if hi >= tgt:
                    sell(ps, 1.0, max(o, tgt) if ps.day != d else tgt, d, "停利")
                    continue
            elif exit_rule == "X2" and not ps.half:
                tgt = ps.entry + 2 * ps.atr
                if hi >= tgt:
                    sell(ps, 0.5, max(o, tgt) if ps.day != d else tgt, d, "先入袋一半")
                    ps.half, ps.stop = True, ps.entry
                    if lo <= ps.stop:                       # 同日跌回買進價（保守）
                        sell(ps, 1.0, ps.stop, d, "保本出場")
                        continue

        # ---- 收盤 ----
        for s, ps in list(pos.items()):
            j = col[s]
            c = C[d, j]
            if np.isnan(c):
                continue
            ps.hi_close = max(ps.hi_close, c)
            if exit_rule == "X1":
                if d - ps.day + 1 >= 10:
                    sell(ps, 1.0, c, d, "持有 10 日")
            elif c < ps.hi_close - 3 * ps.atr:
                pend_sell.add(s)

        val = sum(ps.shares * last_c[d, col[s]] for s, ps in pos.items())
        equity = cash + val
        eq.append(equity)
        expo.append(val / equity if equity else 0)

        # ---- 收盤後決定明天的動作 ----
        st = state.iloc[d]
        keep = [s for s in pos if s not in pend_sell]
        over = len(keep) - SLOTS[st]
        if over > 0:
            worst = sorted(keep, key=lambda s: last_c[d, col[s]] / pos[s].entry)[:over]
            pend_sell.update(worst)
            keep = [s for s in keep if s not in worst]
        room = SLOTS[st] - len(keep)
        if room > 0:
            row = score.iloc[d].dropna().sort_values(ascending=False)
            for s in row.index:
                if s in pos or no_rebuy.get(s) == d:
                    continue
                pend_buy.append(s)
                if len(pend_buy) >= room:
                    break

    res.equity = pd.Series(eq, index=p.dates[start:])
    res.exposure = pd.Series(expo, index=p.dates[start:])
    return res


def benchmark(conn: sqlite3.Connection, p: Panel, state: pd.Series, follow: bool) -> pd.Series:
    tr = A.frame(conn, "TAIEX_TR", adjust=False)["close"].reindex(p.dates).ffill()
    r = tr.pct_change().fillna(0)
    if not follow:
        w = pd.Series(1.0, index=p.dates)
        cost = pd.Series(0.0, index=p.dates)
    else:
        w = state.map(EXPOSURE).shift(1).fillna(1.0)    # t 日決定、t+1 日適用
        cost = w.diff().abs().fillna(0) * 0.001
    daily = (1 + w * r - cost).iloc[WARMUP:]
    daily.iloc[0] = 1.0                                   # 與策略同樣從第 WARMUP 日收盤＝1 開始
    return daily.cumprod()


# ---------------- 指標 ----------------

def stats(eq: pd.Series) -> dict:
    eq = eq / eq.iloc[0] if eq.iloc[0] else eq
    total = eq.iloc[-1] - 1
    n = len(eq)
    dd = (eq / eq.cummax() - 1).min()
    monthly = eq.resample("ME").last().pct_change()
    monthly.iloc[0] = eq.resample("ME").last().iloc[0] / 1.0 - 1
    return {"total": total, "ann": (1 + total) ** (252 / n) - 1, "mdd": dd,
            "rdd": total / abs(dd) if dd else np.nan, "monthly": monthly,
            "m2": int((monthly >= 0.02).sum()), "months": len(monthly)}


def trade_stats(res: Result) -> dict:
    t = pd.DataFrame(res.trades)
    k = pd.DataFrame(res.takes)
    months = max(len(res.equity.resample("ME").last()), 1)
    if t.empty:
        return {"n": 0}
    win = t[t.ret > 0]
    loss = t[t.ret <= 0]
    wins_sum, loss_sum = win.ret.sum(), -loss.ret.sum()
    good_takes = k[k.pnl > 0] if not k.empty else k
    return {"n": len(t), "per_month": len(t) / months, "win_rate": len(win) / len(t),
            "avg_win": win.ret.mean() if len(win) else np.nan, "avg_loss": loss.ret.mean() if len(loss) else np.nan,
            "pf": wins_sum / loss_sum if loss_sum else np.nan, "days": t.days.mean(),
            "profit_takes_per_month": len(good_takes) / months,
            "why": t.why.value_counts().to_dict()}


# ---------------- 報告 ----------------

NAMES = {"X1": "X1 獲利就入袋（+3% 停利、10 日）", "X2": "X2 先入袋一半、其餘抱", "X3": "X3 純趨勢"}


def run(conn: sqlite3.Connection, cfg: dict) -> str:
    p = load_panel(conn)
    sig = signals(conn, p, cfg)
    st = sig["state"]
    b1, b2 = stats(benchmark(conn, p, st, False)), stats(benchmark(conn, p, st, True))
    rows, monthly, details = [], {}, []
    for rule in ("X1", "X2", "X3"):
        for cost in COSTS:
            r = simulate(p, sig, rule, cost)
            s, t = stats(r.equity), trade_stats(r)
            rows.append((rule, cost, s, t, r))
            if cost == "0.6%":
                monthly[rule] = s["monthly"]
    monthly["B1"], monthly["B2"] = b1["monthly"], b2["monthly"]
    pct = lambda x: "—" if x is None or pd.isna(x) else f"{x * 100:+.1f}%"  # noqa: E731
    f2 = lambda x: "—" if x is None or pd.isna(x) else f"{x:.2f}"  # noqa: E731
    tdays = st.iloc[WARMUP + 1:]
    out = [f"# swing-v1 回測結果\n",
           f"規則：[docs/research/swing-v1.md](../../docs/research/swing-v1.md)（事先登記）。",
           f"交易期間 {p.dates[WARMUP + 1].date()} ～ {p.dates[-1].date()}（{len(p.dates) - WARMUP - 1} 個交易日），"
           f"個股 {p.c.shape[1]} 檔。\n",
           "市場環境天數：" + "、".join(f"{k} {int((tdays == k).sum())} 天" for k in SLOTS) + "\n",
           "## 總表\n",
           "| 策略 | 來回成本 | 總報酬 | 年化 | 最大回撤 | 報酬/回撤 | 月報酬≥2% 月數 | 交易數 | 每月交易 | 勝率 | 平均獲利 | 平均虧損 | 獲利因子 | 每月獲利入袋次數 | 平均持有日 | 平均持股 |",
           "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for rule, cost, s, t, r in rows:
        out.append(f"| {NAMES[rule]} | {cost} | {pct(s['total'])} | {pct(s['ann'])} | {pct(s['mdd'])} | {f2(s['rdd'])} | "
                   f"{s['m2']}/{s['months']} | {t.get('n', 0)} | {f2(t.get('per_month'))} | {pct(t.get('win_rate'))} | "
                   f"{pct(t.get('avg_win'))} | {pct(t.get('avg_loss'))} | {f2(t.get('pf'))} | "
                   f"{f2(t.get('profit_takes_per_month'))} | {f2(t.get('days'))} | {pct(r.exposure.mean())} |")
    for name, s in (("B1 加權報酬指數全程持有", b1), ("B2 加權報酬指數＋同樣持股比例", b2)):
        out.append(f"| {name} | — | {pct(s['total'])} | {pct(s['ann'])} | {pct(s['mdd'])} | {f2(s['rdd'])} | "
                   f"{s['m2']}/{s['months']} | — | — | — | — | — | — | — | — | — |")
    out += ["\n## 判斷標準（來回 0.6%）\n"]
    for rule, cost, s, t, r in rows:
        if cost != "0.6%":
            continue
        ok1, ok2 = s["rdd"] > b2["rdd"], s["total"] > 0
        out.append(f"- {NAMES[rule]}：報酬/回撤 {f2(s['rdd'])} vs B2 {f2(b2['rdd'])} → {'✔' if ok1 else '✘'}；"
                   f"總報酬 {pct(s['total'])} → {'✔' if ok2 else '✘'}；"
                   f"**{'通過' if ok1 and ok2 else '未通過'}**。每月平均獲利入袋 {f2(t.get('profit_takes_per_month'))} 次，"
                   f"月報酬 ≥ 2% 的月份 {s['m2']}/{s['months']}。")
    out += ["\n## 各月報酬（來回 0.6%）\n", "| 月份 | " + " | ".join(monthly) + " |",
            "|---|" + "---|" * len(monthly)]
    idx = monthly["X1"].index
    for m in idx:
        out.append(f"| {m.strftime('%Y-%m')} | " + " | ".join(pct(monthly[k].get(m)) for k in monthly) + " |")
    out += ["\n頭尾兩個月不是完整月份。\n", "## 出場原因（來回 0.4%）\n"]
    for rule, cost, s, t, r in rows:
        if cost == "0.4%":
            out.append(f"- {NAMES[rule]}：" + "、".join(f"{k} {v}" for k, v in (t.get("why") or {}).items()))
    return "\n".join(out) + "\n"
