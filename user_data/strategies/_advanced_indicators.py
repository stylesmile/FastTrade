"""进阶技术指标（纯标准库，因果无未来函数）：ADX / Supertrend / 滚动 VWAP。

供 021/022/023 三个 1h 策略使用。每个函数返回与输入等长的列表，未成熟位置为 None。
所有计算只读取当前及之前的 K 线。
"""

from __future__ import annotations

from typing import Any


def ema(values: list[float], period: int) -> list[float | None]:
    """指数移动平均（首值以第 period 个值初始化，前置为 None）。"""
    if period <= 0:
        raise ValueError("period 必须大于 0")
    alpha = 2.0 / (period + 1)
    out: list[float | None] = [None] * len(values)
    prev: float | None = None
    for i, v in enumerate(values):
        if i < period - 1:
            continue
        prev = v if prev is None else v * alpha + prev * (1 - alpha)
        out[i] = prev
    return out


def wilder(values: list[float], period: int) -> list[float | None]:
    """Wilder 平滑（RSI/ADX 用），等价于 alpha=1/period 的 EMA。"""
    if period <= 0 or not values:
        return [None] * len(values)
    alpha = 1.0 / period
    out: list[float | None] = [None] * len(values)
    seed_idx = period - 1
    if seed_idx >= len(values):
        return out
    prev = sum(values[:period]) / period
    out[seed_idx] = prev
    for i in range(seed_idx + 1, len(values)):
        prev = values[i] * alpha + prev * (1 - alpha)
        out[i] = prev
    return out


def adx(high: list[float], low: list[float], close: list[float], period: int = 14) -> tuple[list[float | None], list[float | None], list[float | None]]:
    """ADX 趋势强度 + ±DI 方向。返回 (adx, plus_di, minus_di)。

    ADX>25 通常视为有趋势，<20 视为震荡。+DI>-DI 多头，-DI>+DI 空头。
    """
    n = len(close)
    if n == 0:
        return [], [], []
    tr: list[float] = [0.0] * n
    plus_dm: list[float] = [0.0] * n
    minus_dm: list[float] = [0.0] * n
    for i in range(1, n):
        up = high[i] - high[i - 1]
        down = low[i - 1] - low[i]
        plus_dm[i] = up if (up > down and up > 0) else 0.0
        minus_dm[i] = down if (down > up and down > 0) else 0.0
        tr[i] = max(high[i] - low[i], abs(high[i] - close[i - 1]), abs(low[i] - close[i - 1]))
    tr_s = wilder(tr[1:], period)
    pdm_s = wilder(plus_dm[1:], period)
    mdm_s = wilder(minus_dm[1:], period)
    dx: list[float | None] = [None] * n
    pdi: list[float | None] = [None] * n
    mdi: list[float | None] = [None] * n
    for j in range(len(tr_s)):
        i = j + 1
        if tr_s[j] is None or pdm_s[j] is None or mdm_s[j] is None or tr_s[j] == 0:
            continue
        pdi[i] = 100.0 * pdm_s[j] / tr_s[j]
        mdi[i] = 100.0 * mdm_s[j] / tr_s[j]
        denom = pdi[i] + mdi[i]
        dx[i] = 100.0 * abs(pdi[i] - mdi[i]) / denom if denom else 0.0
    adx_vals = wilder([x if x is not None else 0.0 for x in dx[1:]], period)
    out_adx: list[float | None] = [None] * n
    for j, val in enumerate(adx_vals):
        out_adx[j + 1] = val
    return out_adx, pdi, mdi


def supertrend(high: list[float], low: list[float], close: list[float], period: int = 10, multiplier: float = 3.0) -> tuple[list[float | None], list[int | None]]:
    """Supertrend 线与方向（1 多头 / -1 空头），Wilder ATR。"""
    n = len(close)
    if n == 0:
        return [], []
    atr_vals = wilder([high[i] - low[i] if i > 0 else 0.0 for i in range(n)], period)
    # 用标准 Wilder ATR（含跳空）更准确
    tr: list[float] = [0.0] * n
    for i in range(1, n):
        tr[i] = max(high[i] - low[i], abs(high[i] - close[i - 1]), abs(low[i] - close[i - 1]))
    atr_vals = wilder(tr[1:], period)
    line: list[float | None] = [None] * n
    direction: list[int | None] = [None] * n
    final_up: float | None = None
    final_dn: float | None = None
    trend = 1
    for i in range(1, n):
        a = atr_vals[i - 1] if i - 1 < len(atr_vals) else None
        if a is None:
            continue
        mid = (high[i] + low[i]) / 2.0
        up = mid + multiplier * a
        dn = mid - multiplier * a
        if final_up is None:
            final_up, final_dn = up, dn
            continue
        prev_close = close[i - 1]
        prev_final_up, prev_final_dn = final_up, final_dn
        if prev_close <= prev_final_up:
            final_up = min(up, prev_final_up)
        else:
            final_up = up
        if prev_close >= prev_final_dn:
            final_dn = max(dn, prev_final_dn)
        else:
            final_dn = dn
        if close[i] > prev_final_up:
            trend = 1
        elif close[i] < prev_final_dn:
            trend = -1
        line[i] = final_dn if trend == 1 else final_up
        direction[i] = trend
    return line, direction


def rolling_vwap(candles: list[Any], period: int = 20) -> list[float | None]:
    """滚动成交量加权均价（按典型价×成交量，窗口 period 根）。"""
    n = len(candles)
    out: list[float | None] = [None] * n
    num = 0.0
    den = 0.0
    pv: list[tuple[float, float]] = []
    for i, c in enumerate(candles):
        typical = (c.high + c.low + c.close) / 3.0
        vol = max(float(c.volume), 0.0)
        pv.append((typical * vol, vol))
        num += typical * vol
        den += vol
        if i >= period:
            old_pv, old_vol = pv[i - period]
            num -= old_pv
            den -= old_vol
        if i >= period - 1 and den > 0:
            out[i] = num / den
    return out
