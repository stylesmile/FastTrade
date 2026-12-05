"""web3_032 ETH 5 分钟趋势翻转策略（基于 029 的 5m 适配版）。

5m 上 ETH 的 edge 最弱（纯趋势仅 +1.7%），因此：
- 用更慢的均线（24h/144h）过滤噪声；
- 只做多、敞口更小；
- 成本闸门更严（6 倍往返成本），宁可少交易。
"""
from _intraday5m_base import Intraday5mBase


class Eth5mTrendStrategy(Intraday5mBase):
    """ETH 5m 趋势翻转（只做多、更慢均线）。"""

    name = "web3_032-ETH5m趋势"
    ema_fast_h = 48      # 更慢的快线，ETH 5m 噪声大
    ema_slow_h = 216     # 2592 根 5m
    allow_short = False
    exposure = 0.20
    min_bars_between_trades = 24
    min_hold_bars = 24
    min_edge_mult = 1.0   # ETH 5m 的 edge 很薄（+1.7%），闸门过严会错失全部机会
    param_space = {
        "ema_fast_h": [24, 48],
        "ema_slow_h": [144, 216],
        "exposure": [0.12, 0.20, 0.28],
        "min_edge_mult": [4.0, 6.0, 8.0],
    }
