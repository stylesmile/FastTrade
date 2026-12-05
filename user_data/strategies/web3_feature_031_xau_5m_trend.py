"""web3_031 XAU 5 分钟趋势翻转策略（基于 028 的 5m 适配版）。

5m 数据上的对照实验结论（docs/quant/31）：
- 均值回归在 5m 无效（XAU 纯 MR -15.4%），趋势翻转有效；
- 关闭做空后夏普从 0.92 提升到 1.02、回撤从 5.9% 到 6.6%；
- 最优参数：快线 24h、慢线 72h（288/864 根 5m）、只做多。

XAU(PAXG) 是 5m 上唯一夏普 > 1 的品种，作为本组主力。
"""
from _intraday5m_base import Intraday5mBase


class Xau5mTrendStrategy(Intraday5mBase):
    """XAU 5m 趋势翻转（只做多）。"""

    name = "web3_031-XAU5m趋势"
    ema_fast_h = 24      # 288 根 5m
    ema_slow_h = 216     # 2592 根 5m（更慢的慢线过滤 5m 噪声，分段更稳）
    allow_short = False  # 实测关做空更优
    exposure = 0.30
    min_bars_between_trades = 12
    min_hold_bars = 12
    param_space = {
        "ema_fast_h": [12, 24, 48],
        "ema_slow_h": [72, 144],
        "exposure": [0.20, 0.30, 0.40],
        "min_edge_mult": [3.0, 4.0, 6.0],
    }
