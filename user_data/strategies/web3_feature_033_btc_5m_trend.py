"""web3_033 BTC 5 分钟趋势翻转策略（基于 030 的 5m 适配版）。

5m 上 BTC 只做多的趋势翻转有效（+11.4%、夏普 0.26），但做空严重拖累
（做空版本 -1.3%）。因此只做多、慢线用 144h 过滤噪声。
"""
from _intraday5m_base import Intraday5mBase


class Btc5mTrendStrategy(Intraday5mBase):
    """BTC 5m 趋势翻转（只做多）。"""

    name = "web3_033-BTC5m趋势"
    ema_fast_h = 24      # 288 根 5m
    ema_slow_h = 216     # 2592 根 5m（更慢的慢线，分段更稳）
    allow_short = False  # 做空实测严重拖累
    exposure = 0.25
    min_bars_between_trades = 24
    min_hold_bars = 24
    min_edge_mult = 4.0
    param_space = {
        "ema_fast_h": [12, 24, 48],
        "ema_slow_h": [72, 144],
        "exposure": [0.15, 0.25, 0.35],
        "min_edge_mult": [3.0, 4.0, 6.0],
    }
