"""轻量技术指标：仅依赖标准库，返回与输入等长的列表（未成熟位置为 None）。| Lightweight technical indicators: stdlib-only, returning lists aligned with input (immature positions are None).

目的 | Purpose:
    提供回测策略常用的三种技术指标（SMA / EMA / RSI），不引入第三方依赖，
    并对每个输入值返回同长度的结果，未成熟（数据不足）的位置用 None 填充。
    Provide three common backtesting indicators (SMA / EMA / RSI) without third-party dependencies,
    returning one output per input value with None at immature (insufficient-data) positions.

约定 | Convention:
    - 所有函数校验 period > 0，否则抛 ValueError | All functions require period > 0, else raise ValueError.
    - 返回值与输入等长，前置未成熟位为 None | Return values aligned with input; leading immature positions are None.
"""

import math  # 导入数学库（标准差）| Import math for standard deviation

# 说明：本模块对指标周期做统一的正数校验，避免除零或无效窗口 | Note: this module uniformly validates that period is positive to avoid division by zero or invalid windows.


def sma(values: list[float], period: int) -> list[float | None]:  # 简单移动平均 | Simple moving average
    """简单移动平均 | Simple moving average (SMA).

    Purpose:
        用滚动窗口计算简单移动平均，窗口未填满时结果为 None。
        Compute SMA over a rolling window; result is None until the window is filled.
    Parameters:
        - values: 输入数值序列（通常为收盘价）| Input numeric series (usually closing prices).
        - period: 窗口周期，必须大于 0 | Window period, must be > 0.
    Returns:
        list[float | None]: 与输入等长的 SMA 序列 | SMA series aligned with the input.
    Flow:
        校验周期 -> 用 total 累加当前值并减去滑出窗口的值 -> 窗口成熟后求均值 | Validate period -> accumulate total adding current and subtracting outgoing value -> average once window matures.
    """
    if period <= 0:  # 校验周期为正 | Validate period is positive
        raise ValueError("period 必须大于 0")  # 周期非法抛异常 | Raise error for invalid period
    result: list[float | None] = []  # 结果序列，逐点追加 | Result series, appended point by point
    total = 0.0  # 滚动窗口累加和 | Rolling window sum
    for index, value in enumerate(values):  # 遍历输入序列 | Iterate over the input series
        total += value  # 将当前值加入窗口和 | Add current value to window sum
        if index >= period:  # 窗口已满，需剔除滑出的最旧值 | Window full, remove the oldest outgoing value
            total -= values[index - period]  # 减去滑出窗口的值 | Subtract the outgoing value
        result.append(total / period if index >= period - 1 else None)  # 窗口成熟则求均值，否则 None | Average if window mature, else None
    return result  # 返回 SMA 序列 | Return the SMA series


def ema(values: list[float], period: int) -> list[float | None]:  # 指数移动平均 | Exponential moving average
    """指数移动平均，首值使用第一根 K 线初始化。| Exponential moving average (EMA), initialized with the first valid value.

    Purpose:
        用指数加权方式计算移动平均，首值以窗口首个有效值初始化。
        Compute a weighted exponential moving average, initialized with the first valid value in the window.
    Parameters:
        - values: 输入数值序列 | Input numeric series.
        - period: 周期，必须大于 0 | Period, must be > 0.
    Returns:
        list[float | None]: 与输入等长的 EMA 序列 | EMA series aligned with the input.
    Flow:
        校验周期 -> 计算平滑系数 alpha -> 逐点递推，窗口未满填 None | Validate period -> compute smoothing factor alpha -> recurse point by point, filling None before window matures.
    """
    if period <= 0:  # 校验周期为正 | Validate period is positive
        raise ValueError("period 必须大于 0")  # 周期非法抛异常 | Raise error for invalid period
    alpha = 2 / (period + 1)  # 平滑系数 | Smoothing factor
    result: list[float | None] = []  # 结果序列 | Result series
    previous: float | None = None  # 上一期 EMA 值，初始 None | Previous EMA value, initially None
    for index, value in enumerate(values):  # 遍历输入序列 | Iterate over the input series
        if index < period - 1:  # 窗口未成熟 | Window not yet mature
            result.append(None)  # 填充 None | Append None
            continue  # 进入下一轮 | Move to next iteration
        if previous is None:  # 首个有效值，直接初始化 | First valid value, initialize directly
            previous = value  # 用当前值作为初始 EMA | Use current value as initial EMA
        else:  # 已有上一期值，按公式递推 | Previous exists, recurse by formula
            previous = value * alpha + previous * (1 - alpha)  # EMA 递推公式 | EMA recursion formula
        result.append(previous)  # 追加当前 EMA | Append current EMA
    return result  # 返回 EMA 序列 | Return the EMA series


def rsi(values: list[float], period: int = 14) -> list[float | None]:  # 相对强弱指标 | Relative strength index
    """相对强弱指标（Wilder 平滑）。| Relative strength index (Wilder's smoothing).

    Purpose:
        用 Wilder 平滑计算 RSI，衡量涨跌动能，取值 0~100。
        Compute RSI with Wilder's smoothing to measure momentum, ranging from 0 to 100.
    Parameters:
        - values: 输入数值序列（通常为收盘价）| Input numeric series (usually closing prices).
        - period: 周期，默认 14，必须大于 0 | Period, default 14, must be > 0.
    Returns:
        list[float | None]: 与输入等长的 RSI 序列 | RSI series aligned with the input.
    Flow:
        校验周期 -> 用全 None 初始化结果 -> 计算首个平均涨跌并求首值 -> 逐点用 Wilder 平滑更新 | Validate period -> init result with all None -> compute initial average gains/losses and first value -> update each point with Wilder smoothing.
    """
    if period <= 0:  # 校验周期为正 | Validate period is positive
        raise ValueError("period 必须大于 0")  # 周期非法抛异常 | Raise error for invalid period
    result: list[float | None] = [None] * len(values)  # 用 None 初始化等长结果 | Init equal-length result with None
    if len(values) <= period:  # 数据不足一个周期 | Not enough data for one period
        return result  # 直接返回全 None 结果 | Return all-None result directly

    gains = 0.0  # 初始窗口涨幅累计 | Cumulative gains in initial window
    losses = 0.0  # 初始窗口跌幅累计 | Cumulative losses in initial window
    for index in range(1, period + 1):  # 遍历初始窗口（含第 period 项）| Iterate initial window (inclusive of index period)
        delta = values[index] - values[index - 1]  # 相邻差值 | Consecutive difference
        gains += max(delta, 0.0)  # 累加上涨幅度 | Accumulate upward move
        losses += max(-delta, 0.0)  # 累加下跌幅度 | Accumulate downward move
    avg_gain = gains / period  # 初始平均涨幅 | Initial average gain
    avg_loss = losses / period  # 初始平均跌幅 | Initial average loss
    result[period] = 100.0 if avg_loss == 0 else 100 - 100 / (1 + avg_gain / avg_loss)  # 计算首个 RSI（无跌幅时为 100）| Compute first RSI (100 when no losses)

    for index in range(period + 1, len(values)):  # 逐点更新后续 RSI | Update subsequent RSI point by point
        delta = values[index] - values[index - 1]  # 相邻差值 | Consecutive difference
        avg_gain = (avg_gain * (period - 1) + max(delta, 0.0)) / period  # Wilder 平滑平均涨幅 | Wilder-smoothed average gain
        avg_loss = (avg_loss * (period - 1) + max(-delta, 0.0)) / period  # Wilder 平滑平均跌幅 | Wilder-smoothed average loss
        result[index] = 100.0 if avg_loss == 0 else 100 - 100 / (1 + avg_gain / avg_loss)  # 计算并写入当前 RSI | Compute and write current RSI
    return result  # 返回 RSI 序列 | Return the RSI series


def stddev(values: list[float], period: int) -> list[float | None]:
    """滚动标准差（总体标准差，除以 N），窗口未填满处为 None。

    参数 | Parameters:
        values: 输入数值序列 | Input numeric series.
        period: 窗口周期，必须为正 | Window period, must be positive.

    返回 | Returns:
        list[float | None]: 与输入等长的标准差序列 | Stddev series aligned with input.
    """
    if period <= 0:  # 校验周期 | Validate period
        raise ValueError("period 必须大于 0")  # 非法周期 | Invalid
    result: list[float | None] = []  # 结果序列 | Result series
    for index in range(len(values)):  # 逐点计算 | Compute point by point
        if index < period - 1:  # 窗口未成熟 | Window not mature
            result.append(None)  # 填 None | Append None
            continue  # 下一点 | Next
        window = values[index - period + 1 : index + 1]  # 取窗口 | Take window
        mean = sum(window) / period  # 窗口均值 | Window mean
        variance = sum((v - mean) ** 2 for v in window) / period  # 总体方差 | Population variance
        result.append(math.sqrt(variance))  # 标准差 | Standard deviation
    return result  # 返回 | Return


def macd(values: list[float], fast: int = 12, slow: int = 26, signal: int = 9) -> tuple[list[float | None], list[float | None], list[float | None]]:
    """MACD：返回 (DIF, DEA, MACD柱) 三条等长序列。

    DIF = EMA(fast) - EMA(slow)；DEA = DIF 的 signal 期 EMA；
    MACD 柱 = 2 × (DIF - DEA)。前期数据不足处为 None。

    参数 | Parameters:
        values: 输入收盘价序列 | Close price series.
        fast/slow/signal: 快线/慢线/信号周期 | Fast/slow/signal periods.

    返回 | Returns:
        tuple: (DIF 序列, DEA 序列, MACD 柱序列) | (DIF, DEA, histogram) series.
    """
    if min(fast, slow, signal) <= 0:  # 校验周期 | Validate periods
        raise ValueError("周期必须大于 0")  # 非法 | Invalid
    ema_fast = ema(values, fast)  # 快线 EMA | Fast EMA
    ema_slow = ema(values, slow)  # 慢线 EMA | Slow EMA
    dif: list[float | None] = []  # DIF 序列 | DIF series
    for i in range(len(values)):  # 逐点求差 | Difference point by point
        a, b = ema_fast[i], ema_slow[i]  # 快慢线值 | Fast/slow values
        dif.append(a - b if a is not None and b is not None else None)  # DIF | DIF
    # DEA 是 DIF 的 EMA；把 None 视为缺失，用有效段计算后对齐回填
    valid = [v for v in dif if v is not None]  # 有效 DIF | Valid DIF values
    dea_valid = ema(valid, signal)  # 有效段 EMA | EMA over valid values
    dea: list[float | None] = [None] * len(dif)  # 对齐容器 | Aligned container
    start = next((i for i, v in enumerate(dif) if v is not None), len(dif))  # 起始位置 | Start index
    for i, v in enumerate(dea_valid):  # 回填 | Back-fill
        dea[start + i] = v  # 对齐 | Align
    hist: list[float | None] = []  # MACD 柱 | Histogram
    for i in range(len(values)):  # 逐点计算 | Compute point by point
        d, s = dif[i], dea[i]  # DIF/DEA | DIF/DEA
        hist.append(2 * (d - s) if d is not None and s is not None else None)  # 柱 | Histogram
    return dif, dea, hist  # 返回三条序列 | Return three series


def bollinger(values: list[float], period: int = 20, num_std: float = 2.0) -> tuple[list[float | None], list[float | None], list[float | None]]:
    """布林带：返回 (中轨, 上轨, 下轨)，中轨为 SMA，上下轨为中轨 ± N×标准差。

    参数 | Parameters:
        values: 输入价格序列 | Price series.
        period: 窗口周期 | Window period.
        num_std: 标准差倍数 | Standard deviation multiplier.

    返回 | Returns:
        tuple: (中轨, 上轨, 下轨) 三条等长序列 | (middle, upper, lower) series.
    """
    if period <= 0:  # 校验周期 | Validate period
        raise ValueError("period 必须大于 0")  # 非法 | Invalid
    mid = sma(values, period)  # 中轨 | Middle band
    dev = stddev(values, period)  # 标准差 | Stddev
    upper: list[float | None] = []  # 上轨 | Upper band
    lower: list[float | None] = []  # 下轨 | Lower band
    for i in range(len(values)):  # 逐点计算 | Compute point by point
        if mid[i] is None or dev[i] is None:  # 未成熟 | Immature
            upper.append(None)  # 填 None | Append None
            lower.append(None)  # 填 None | Append None
        else:  # 成熟 | Mature
            upper.append(mid[i] + num_std * dev[i])  # 上轨 | Upper
            lower.append(mid[i] - num_std * dev[i])  # 下轨 | Lower
    return mid, upper, lower  # 返回三条序列 | Return three bands


def atr(high: list[float], low: list[float], close: list[float], period: int = 14) -> list[float | None]:
    """平均真实波幅 ATR（Wilder 平滑），窗口未成熟处为 None。

    真实波幅 TR = max(高-低, |高-前收|, |低-前收|)。

    参数 | Parameters:
        high/low/close: 最高价/最低价/收盘价序列 | High/low/close series.
        period: 平滑周期 | Smoothing period.

    返回 | Returns:
        list[float | None]: 与输入等长的 ATR 序列 | ATR series aligned with input.
    """
    if period <= 0:  # 校验周期 | Validate period
        raise ValueError("period 必须大于 0")  # 非法 | Invalid
    n = min(len(high), len(low), len(close))  # 有效长度 | Valid length
    result: list[float | None] = [None] * n  # 结果 | Result
    if n <= period:  # 数据不足 | Not enough data
        return result  # 全 None | All None
    trs: list[float] = []  # 真实波幅序列 | True ranges
    for i in range(n):  # 逐点计算 TR | Compute TR
        if i == 0:  # 首根无前收 | First bar has no previous close
            trs.append(high[i] - low[i])  # 高-低 | High-low
        else:  # 有前收 | Has previous close
            trs.append(max(high[i] - low[i], abs(high[i] - close[i - 1]), abs(low[i] - close[i - 1])))  # TR 公式 | TR formula
    prev = sum(trs[:period]) / period  # 初始 ATR | Initial ATR
    result[period - 1] = prev  # 首个值 | First value
    for i in range(period, n):  # Wilder 平滑 | Wilder smoothing
        prev = (prev * (period - 1) + trs[i]) / period  # 递推 | Recursion
        result[i] = prev  # 写入 | Write
    return result  # 返回 | Return


def kdj(high: list[float], low: list[float], close: list[float], period: int = 9) -> tuple[list[float | None], list[float | None], list[float | None]]:
    """随机指标 KDJ：返回 (K, D, J) 三条等长序列，前期未成熟处为 None。

    RSV = (收盘 - 近N日最低) / (近N日最高 - 近N日最低) × 100；
    K = 2/3×前K + 1/3×RSV；D = 2/3×前D + 1/3×K；J = 3K - 2D。

    参数 | Parameters:
        high/low/close: 价格序列 | Price series.
        period: 回溯周期 | Look-back period.

    返回 | Returns:
        tuple: (K, D, J) 三条序列 | (K, D, J) series.
    """
    if period <= 0:  # 校验周期 | Validate period
        raise ValueError("period 必须大于 0")  # 非法 | Invalid
    n = min(len(high), len(low), len(close))  # 有效长度 | Valid length
    k_vals: list[float | None] = [None] * n  # K 序列 | K series
    d_vals: list[float | None] = [None] * n  # D 序列 | D series
    j_vals: list[float | None] = [None] * n  # J 序列 | J series
    prev_k, prev_d = 50.0, 50.0  # 初始值 50 | Initial 50
    for i in range(n):  # 逐点计算 | Compute point by point
        if i < period - 1:  # 窗口未成熟 | Immature
            continue  # 跳过 | Skip
        window_high = max(high[i - period + 1 : i + 1])  # 近N日最高 | N-day high
        window_low = min(low[i - period + 1 : i + 1])  # 近N日最低 | N-day low
        rsv = 50.0 if window_high == window_low else (close[i] - window_low) / (window_high - window_low) * 100  # RSV | RSV
        prev_k = (2 * prev_k + rsv) / 3  # K 平滑 | K smoothing
        prev_d = (2 * prev_d + prev_k) / 3  # D 平滑 | D smoothing
        k_vals[i] = prev_k  # 写入 K | Write K
        d_vals[i] = prev_d  # 写入 D | Write D
        j_vals[i] = 3 * prev_k - 2 * prev_d  # J | J
    return k_vals, d_vals, j_vals  # 返回三条序列 | Return three series


def _wilder(values: list[float], period: int) -> list[float | None]:
    """Wilder 平滑（RSI/ADX 共用）：等价于 alpha=1/period 的指数平滑，前置 period-1 位为 None。"""
    out: list[float | None] = [None] * len(values)
    if period <= 0 or len(values) < period:
        return out
    seed = sum(values[:period]) / period
    out[period - 1] = seed
    prev = seed
    for i in range(period, len(values)):
        prev = (prev * (period - 1) + values[i]) / period
        out[i] = prev
    return out


def adx(high: list[float], low: list[float], close: list[float], period: int = 14) -> tuple[list[float | None], list[float | None], list[float | None]]:
    """平均趋向指标 ADX 与 ±DI，三条等长序列，未成熟位为 None。

    ADX 只度量趋势强度（0~100，>25 通常视为有趋势），方向由 +DI/-DI 给出。
    用于趋势/震荡自适应策略的"市场状态闸门"：ADX 低时切换到均值回归。

    参数 | Parameters:
        high/low/close: 价格序列 | Price series.
        period: 回溯周期，默认 14 | Look-back period.

    返回 | Returns:
        tuple: (ADX, +DI, -DI) 三条序列 | (ADX, +DI, -DI) series.
    """
    if period <= 0:
        raise ValueError("period 必须大于 0")
    n = min(len(high), len(low), len(close))
    if n == 0:
        return [], [], []
    tr = [0.0] * n
    plus_dm = [0.0] * n
    minus_dm = [0.0] * n
    for i in range(1, n):
        up = high[i] - high[i - 1]
        down = low[i - 1] - low[i]
        plus_dm[i] = up if (up > down and up > 0) else 0.0
        minus_dm[i] = down if (down > up and down > 0) else 0.0
        tr[i] = max(high[i] - low[i], abs(high[i] - close[i - 1]), abs(low[i] - close[i - 1]))
    tr_s = _wilder(tr[1:], period)
    pdm_s = _wilder(plus_dm[1:], period)
    mdm_s = _wilder(minus_dm[1:], period)
    pdi: list[float | None] = [None] * n
    mdi: list[float | None] = [None] * n
    dx: list[float | None] = [None] * n
    for j in range(len(tr_s)):
        i = j + 1
        t, p, m = tr_s[j], pdm_s[j], mdm_s[j]
        if t is None or p is None or m is None or t == 0:
            continue
        pdi[i] = 100.0 * p / t
        mdi[i] = 100.0 * m / t
        denom = pdi[i] + mdi[i]
        dx[i] = 100.0 * abs(pdi[i] - mdi[i]) / denom if denom else 0.0
    adx_s = _wilder([v if v is not None else 0.0 for v in dx[1:]], period)
    result: list[float | None] = [None] * n
    for j, val in enumerate(adx_s):
        result[j + 1] = val
    return result, pdi, mdi


def efficiency_ratio(values: list[float], period: int = 20) -> list[float | None]:
    """Kaufman 效率系数：方向净位移 / 路径总长度，落在 0~1，前置未成熟位为 None。

    接近 1 表示单边趋势（净位移≈路径长度），接近 0 表示来回震荡。
    与 ADX 同为市场状态闸门，但对趋势持续性更敏感、滞后更短。

    参数 | Parameters:
        values: 价格序列 | Price series.
        period: 回看窗口 | Look-back window.

    返回 | Returns:
        list[float | None]: 效率系数序列 | Efficiency-ratio series.
    """
    if period <= 0:
        raise ValueError("period 必须大于 0")
    out: list[float | None] = [None] * len(values)
    for i in range(period - 1, len(values)):
        window = values[i - period + 1 : i + 1]
        direction = abs(window[-1] - window[0])
        volatility = sum(abs(window[k] - window[k - 1]) for k in range(1, len(window)))
        out[i] = direction / volatility if volatility > 0 else 0.0
    return out
