"""016 BTC 4h 双向趋势网格（10 倍杠杆）。

基于 _grid4h_common，经训练/验证切分确认 BTC 4h 上稳健正收益。
"""
from _grid4h_common import Grid4HBase


class BtcGrid4hStrategy(Grid4HBase):
    """BTC 4h 趋势网格。"""

    name = "016-BTC趋势网格4h"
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
