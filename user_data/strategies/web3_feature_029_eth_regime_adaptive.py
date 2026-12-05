"""web3_029 ETH 市场状态自适应策略（1h，10 倍杠杆）。

与 028 共用 _regime_adaptive_base；ETH 1h 噪音更大，门槛更保守：
趋势分阈值更高、敞口更小、震荡态 RSI 更极端才入场。
"""
from _regime_adaptive_base import RegimeAdaptiveBase


class EthRegimeAdaptiveStrategy(RegimeAdaptiveBase):
    """ETH 自适应策略（保守参数）。"""

    name = "web3_029-ETH状态自适应"
    # 5 年寻优：高趋势门槛(0.9)+中等吊灯(k=5) → 年化 +20.9%、回撤 14.9%、夏普 0.40
    chandelier_mult = 5.0
    regime_high = 0.90
    exposure_trend = 0.20
    exposure_range = 0.20
    stoploss = 0.09
    regime_low = 0.38
    rsi_oversold = 32
    rsi_overbought = 68
    param_space = {
        "regime_high": [0.58, 0.62, 0.68],
        "regime_low": [0.32, 0.38, 0.42],
        "chandelier_mult": [2.5, 3.0, 3.5],
        "exposure_trend": [0.18, 0.24, 0.32],
    }
