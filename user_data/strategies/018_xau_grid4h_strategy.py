"""018 XAU(PAXG) 4h 双向趋势网格（10 倍杠杆）。

基于 _grid4h_common；黄金 4h 上较 1h 收益低但回撤可控。
"""
from _grid4h_common import Grid4HBase


class XauGrid4hStrategy(Grid4HBase):
    """XAU(PAXG) 4h 趋势网格。"""

    name = "018-XAU趋势网格4h"
    exposure = 0.5
    slope_lookback = 200
    target_profit = 0.06
    stoploss = 0.04
    param_space = {
        "stoploss": [0.03, 0.04, 0.06],
        "target_profit": [0.06, 0.10, 0.15],
        "exposure": [0.3, 0.5, 0.8],
        "slope_lookback": [120, 200, 300],
    }
