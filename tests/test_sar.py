import numpy as np
import pandas as pd

from twtm.site.analysis import parabolic_sar, sar_info


def _df(close, spread=1.0):
    c = np.asarray(close, float)
    idx = pd.bdate_range("2026-01-01", periods=len(c))
    return pd.DataFrame({"open": c, "high": c + spread, "low": c - spread, "close": c}, index=idx)


def test_uptrend_sar_below_lows_and_accelerates():
    df = _df(np.arange(100, 130))
    sar, up = parabolic_sar(df)
    assert (up.iloc[1:] == 1).all()
    assert (sar.iloc[1:] < df["low"].iloc[1:]).all()
    gaps = (df["close"] - sar).iloc[5:]
    assert gaps.iloc[-1] < gaps.iloc[0]          # AF 增加，SAR 追得越來越緊
    assert sar.attrs["next_up"] is True and sar.attrs["next"] < df["low"].iloc[-1]


def test_first_step_matches_wilder_formula():
    df = _df([98, 100, 103, 106])
    sar, _ = parabolic_sar(df)
    # 起始 SAR＝第 1 根低點 97、EP＝第 1 根高點 99 → 97.04，但不得高於前兩日低點 → 97
    assert sar.iloc[1] == 97
    # 第 3 根：97 + 0.04 × (101 − 97)＝97.16，仍受第 1 根低點 97 限制
    assert sar.iloc[2] == 97
    # 第 4 根：97 + 0.06 × (104 − 97)＝97.42（第 2、3 根連創新高，AF＝0.06）
    assert abs(sar.iloc[3] - 97.42) < 1e-9


def test_reversal_to_downtrend():
    df = _df(list(range(100, 120)) + list(range(118, 95, -3)))
    sar, up = parabolic_sar(df)
    d2 = df.assign(sar=sar, sar_up=up)
    d2.attrs["sar_next"], d2.attrs["sar_next_up"] = sar.attrs["next"], sar.attrs["next_up"]
    info = sar_info(d2)
    assert info["up"] is False and info["days"] >= 1
    assert sar.attrs["next"] > df["high"].iloc[-1]
