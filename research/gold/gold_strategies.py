"""黄金期货候选策略信号生成器。

每个函数返回 (signals, atr)，signals 与行情等长：1=做多、-1=做空、0=空仓。
所有指标只使用截至当前 K 线的数据，下一根开盘成交，无未来函数。
"""

from __future__ import annotations

import numpy as np
import pandas as pd


def compute_atr(df: pd.DataFrame, period: int = 14) -> np.ndarray:
    """计算 ATR（真实波幅均值），用于波动率止损与仓位控制。"""
    high = df["high"].to_numpy(dtype=float)
    low = df["low"].to_numpy(dtype=float)
    close = df["close"].to_numpy(dtype=float)
    prev_close = np.concatenate([[close[0]], close[:-1]])
    tr = np.maximum.reduce([
        high - low,
        np.abs(high - prev_close),
        np.abs(low - prev_close),
    ])
    atr = pd.Series(tr).rolling(period, min_periods=1).mean().to_numpy()
    return atr


def ema(values: np.ndarray, period: int) -> np.ndarray:
    """指数移动平均。"""
    return pd.Series(values).ewm(span=period, adjust=False).mean().to_numpy()


def rsi(values: np.ndarray, period: int) -> np.ndarray:
    """Relative Strength Index。"""
    series = pd.Series(values)
    delta = series.diff()
    gain = delta.clip(lower=0).ewm(alpha=1 / period, adjust=False).mean()
    loss = (-delta.clip(upper=0)).ewm(alpha=1 / period, adjust=False).mean()
    rs = gain / loss.replace(0, np.nan)
    out = 100 - 100 / (1 + rs)
    return out.fillna(50).to_numpy()


def ma_trend_signals(
    df: pd.DataFrame,
    fast: int = 10,
    slow: int = 40,
    atr_period: int = 14,
    use_filter: bool = True,
) -> tuple[np.ndarray, np.ndarray]:
    """双均线趋势：快线上穿慢线做多，下穿做空；可用长周期均线过滤震荡。"""
    close = df["close"].to_numpy(dtype=float)
    atr = compute_atr(df, atr_period)
    f, s = ema(close, fast), ema(close, slow)
    sig = np.where(f > s, 1, -1).astype(float)
    if use_filter and slow * 2 < len(close):
        long_ma = ema(close, slow * 2)
        sig = np.where(np.abs(f - s) < atr * 0.5, 0, sig)  # 均线纠缠时空仓
        sig = np.where(f < long_ma, np.minimum(sig, 0), sig)  # 长周期下方禁止做多
    sig[:slow] = 0
    return sig, atr


def breakout_signals(
    df: pd.DataFrame,
    window: int = 10,
    exit_window: int = 5,
    atr_period: int = 14,
    volume_filter: float = 1.0,
) -> tuple[np.ndarray, np.ndarray]:
    """唐奇安通道突破：突破 N 日高点做多，跌破 N 日低点做空；反向突破平仓。"""
    high = df["high"].to_numpy(dtype=float)
    low = df["low"].to_numpy(dtype=float)
    close = df["close"].to_numpy(dtype=float)
    volume = df["volume"].to_numpy(dtype=float)
    atr = compute_atr(df, atr_period)
    n = len(close)
    sig = np.zeros(n)
    position = 0
    for i in range(window, n):
        hh = high[i - window:i].max()
        ll = low[i - window:i].min()
        vol_ok = volume[i] >= np.mean(volume[i - window:i]) * volume_filter
        # 反向小幅突破平仓（窗口起点需夹紧，避免 exit_window > i 时切片为空）
        exit_start = max(0, i - exit_window)
        exit_slice = slice(exit_start, i)
        if close[i] > hh and vol_ok:
            position = 1
        elif close[i] < ll and vol_ok:
            position = -1
        elif position == 1 and close[i] < low[exit_slice].min():
            position = 0
        elif position == -1 and close[i] > high[exit_slice].max():
            position = 0
        sig[i] = position
    return sig, atr


def momentum_reversion_signals(
    df: pd.DataFrame,
    period: int = 7,
    oversold: float = 30,
    overbought: float = 70,
    trend_period: int = 40,
    atr_period: int = 14,
) -> tuple[np.ndarray, np.ndarray]:
    """RSI 均值回归 + 趋势过滤：顺趋势方向做超买超卖反转。"""
    close = df["close"].to_numpy(dtype=float)
    atr = compute_atr(df, atr_period)
    r = rsi(close, period)
    trend = ema(close, trend_period)
    n = len(close)
    sig = np.zeros(n)
    position = 0
    for i in range(trend_period, n):
        if close[i] > trend[i] and r[i] < oversold:
            position = 1
        elif close[i] < trend[i] and r[i] > overbought:
            position = -1
        elif (position == 1 and r[i] > 60) or (position == -1 and r[i] < 40):
            position = 0
        sig[i] = position
    return sig, atr


def combined_signals(
    df: pd.DataFrame,
    fast: int = 8,
    slow: int = 30,
    rsi_period: int = 7,
    atr_period: int = 14,
    trend_filter: bool = True,
) -> tuple[np.ndarray, np.ndarray]:
    """均线趋势 + RSI 确认：快线方向定方向，RSI 极端值确认入场。"""
    close = df["close"].to_numpy(dtype=float)
    atr = compute_atr(df, atr_period)
    f, s = ema(close, fast), ema(close, slow)
    r = rsi(close, rsi_period)
    n = len(close)
    sig = np.zeros(n)
    position = 0
    for i in range(slow, n):
        bull = f[i] > s[i]
        bear = f[i] < s[i]
        if bull and r[i] < 45 and position != 1:
            position = 1
        elif bear and r[i] > 55 and position != -1:
            position = -1
        elif (position == 1 and r[i] > 68) or (position == -1 and r[i] < 32):
            position = 0
        if trend_filter and i > slow:
            if f[i] < ema(close, slow * 2)[i]:
                position = min(position, 0)
        sig[i] = position
    return sig, atr


def mean_reversion_signals(
    df: pd.DataFrame,
    lookback: int = 10,
    z_entry: float = 1.2,
    z_exit: float = 0.3,
    atr_period: int = 14,
    max_hold: int = 5,
) -> tuple[np.ndarray, np.ndarray]:
    """布林带 Z 分数均值回归：价格偏离均线 N 个标准差后反向开仓，回归即平仓。

    逆势特征（价格高于均线做空、低于均线做多），适合震荡/下跌行情；
    用 max_hold 限制持仓天数，避免趋势行情中被反压。
    """
    close = df["close"].to_numpy(dtype=float)
    atr = compute_atr(df, atr_period)
    series = pd.Series(close)
    ma = series.rolling(lookback).mean().to_numpy()
    sd = series.rolling(lookback).std().to_numpy()
    z = (close - ma) / np.where(sd > 0, sd, np.nan)
    n = len(close)
    sig = np.zeros(n)
    position = 0
    hold = 0
    for i in range(lookback, n):
        if not np.isfinite(z[i]):
            sig[i] = position
            continue
        hold += 1 if position != 0 else 0
        if position == 0:
            if z[i] > z_entry:
                position, hold = -1, 0
            elif z[i] < -z_entry:
                position, hold = 1, 0
        else:
            if (position == -1 and z[i] <= z_exit) or (position == 1 and z[i] >= -z_exit) or hold >= max_hold:
                position, hold = 0, 0
        sig[i] = position
    return sig, atr


def dual_ma_signals(
    df: pd.DataFrame,
    fast: int = 5,
    slow: int = 20,
    atr_period: int = 14,
    use_regime: bool = True,
) -> tuple[np.ndarray, np.ndarray]:
    """双均线方向 + 长周期 regime 过滤：只在顺周期时持仓，否则空仓。

    相比 ma_trend_signals，本策略把「震荡空仓」放在最优先，
    通过 regime 均线判断大方向，减少反复打脸。
    """
    close = df["close"].to_numpy(dtype=float)
    atr = compute_atr(df, atr_period)
    f, s = ema(close, fast), ema(close, slow)
    regime = ema(close, slow * 3)
    sig = np.zeros(len(close))
    for i in range(slow * 3, len(close)):
        if f[i] > s[i] and close[i] > regime[i]:
            sig[i] = 1
        elif f[i] < s[i] and close[i] < regime[i]:
            sig[i] = -1
    sig[: slow * 3] = 0
    return sig, atr
