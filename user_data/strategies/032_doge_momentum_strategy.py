"""032 DOGE 1h 动量策略（10 倍杠杆）。

基于 _momentum9_base（EMA150 长趋势 + RSI 强动量，5 年数据验证的 013 逻辑），
按 DOGE 品种特性微调。5 年回测结果见文档 23。
"""
from _momentum9_base import Momentum9Base


class DogeMomentumStrategy(Momentum9Base):
    """032-DOGE 1h 动量。"""

    rsi_long = 66   # 5 年寻优
    rsi_short = 34
    exposure = 0.2
    target_profit = 0.1
    name = "032-DOGE 1h动量"
    param_space = {
        "ema_slow": [100, 150, 200],
        "rsi_long": [56, 62, 66],
        "rsi_short": [34, 38, 44],
        "target_profit": [0.04, 0.06, 0.10],
        "exposure": [0.2, 0.3, 0.5],
    }
