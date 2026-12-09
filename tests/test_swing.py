import numpy as np
import pandas as pd
import pytest

from twtm.backtest import swing as S


def _panel(path, n=S.WARMUP + 15):
    dates = pd.bdate_range("2026-01-01", periods=n)
    c = pd.DataFrame({"1101": path(np.arange(n))}, index=dates, dtype=float)
    o, h, l = c.copy(), c * 1.0, c * 1.0
    return S.Panel(dates, o, h, l, c, c * 1e8, {"1101": "X"})


def _sig(p, atr=2.0, state="積極做多"):
    score = pd.DataFrame({"1101": 1.0}, index=p.dates)
    return {"score": score, "atr": pd.DataFrame({"1101": atr}, index=p.dates),
            "state": pd.Series(state, index=p.dates)}


def test_x1_takes_profit_at_3pct_net_of_costs():
    # 買進後第 3 天最高價碰到 +3%
    p = _panel(lambda i: np.full(len(i), 100.0))
    d0 = S.WARMUP + 1
    p.h.iloc[d0 + 2, 0] = 104
    r = S.simulate(p, _sig(p), "X1", "0.4%")
    t = r.trades[0]
    assert t["why"] == "停利"
    assert t["ret"] == pytest.approx(103 * (1 - 0.0035) / (100 * 1.0005) - 1)
    # 20% 權重 → 帳戶報酬約 0.2 × 2.6%
    assert r.equity.iloc[d0 + 2 - S.WARMUP] == pytest.approx(1 + 0.2 * t["ret"], rel=1e-6)


def test_stop_first_when_both_hit_same_day():
    p = _panel(lambda i: np.full(len(i), 100.0))
    d0 = S.WARMUP + 1
    p.h.iloc[d0 + 1, 0], p.l.iloc[d0 + 1, 0] = 110, 90
    r = S.simulate(p, _sig(p, atr=2.0), "X1", "0.4%")
    assert r.trades[0]["why"] == "停損"
    assert r.trades[0]["ret"] == pytest.approx(96 * (1 - 0.0035) / (100 * 1.0005) - 1)


def test_x2_half_then_breakeven():
    p = _panel(lambda i: np.full(len(i), 100.0))
    d0 = S.WARMUP + 1
    p.h.iloc[d0 + 1, 0] = 105            # +1R（R = 2 ATR = 4）
    p.l.iloc[d0 + 3, 0] = 99             # 跌回買進價 → 剩下一半保本出場
    r = S.simulate(p, _sig(p), "X2", "0.4%")
    whys = [k["why"] for k in r.takes]
    assert whys[:2] == ["先入袋一半", "保本出場"]


def test_defense_state_limits_slots_and_no_limit_up_buy():
    p = _panel(lambda i: np.full(len(i), 100.0))
    d0 = S.WARMUP + 1
    p.o.iloc[d0, 0] = 110                # 開盤漲停 → 當天不買
    r = S.simulate(p, _sig(p, state="防禦模式"), "X3", "0.4%")
    assert r.exposure.iloc[1] == 0 and r.exposure.iloc[2] > 0.19
