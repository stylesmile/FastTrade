"""A股策略共享工具：市场状态（趋势）过滤器。

下跌趋势中趋势跟随策略易产生假突破，导致反复亏损。本模块提供纯函数
``in_uptrend``：仅当最新收盘价站上 N 日均线时才允许开多。以 ``_`` 开头，
loader 会跳过，不作为独立策略加载。
"""

from __future__ import annotations


def in_uptrend(closes: list[float], index: int, *, period: int = 120) -> bool:
    """判断 index 处是否处于上升趋势（收盘价在 period 日均线之上）。

    只看 index 及之前的数据，无未来函数。

    参数:
        closes: 收盘价序列（已按时间升序）| Close series.
        index: 当前 K 线下标 | Current bar index.
        period: 均线周期，默认 120（约半年日线）| MA period.

    返回:
        bool: 预热不足或价格不在线上返回 False，否则 True。
    """
    if index < period - 1 or index >= len(closes):  # 预热不足 / 越界 | Not enough history
        return False
    window = closes[index - period + 1:index + 1]  # 当前及之前 period 根 | Current + prior bars
    if not window:  # 防御 | Defensive
        return False
    ma = sum(window) / len(window)  # 简单均线 | Simple moving average
    return closes[index] > ma  # 收盘在均线上方为上升 | Above MA means uptrend
