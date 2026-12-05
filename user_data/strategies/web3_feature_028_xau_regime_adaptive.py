"""web3_028 XAU 市场状态自适应策略（1h，10 倍杠杆）。

趋势态（ER+ADX 趋势分高）用 EMA 方向 + DI 确认做趋势；
震荡态用 RSI + 布林轨做均值回归；带滞回避免状态抖动。
5 年数据显示 XAU(PAXG) 是趋势/震荡判别最有效的品种，优先用此策略。
"""
from _regime_adaptive_base import RegimeAdaptiveBase


class XauRegimeAdaptiveStrategy(RegimeAdaptiveBase):
    """XAU 自适应策略。"""

    name = "web3_028-XAU状态自适应"
    # 5 年寻优：放宽吊灯止损显著改善（k=8 时夏普 0.61、年化 +7.1%、回撤 7.6%）
    chandelier_mult = 8.0
    regime_high = 0.60
    exposure_trend = 0.30
    exposure_range = 0.18
    stoploss = 0.08
    rsi_oversold = 35
    rsi_overbought = 65
    param_space = {
        "regime_high": [0.55, 0.60, 0.65],
        "regime_low": [0.35, 0.40, 0.45],
        "chandelier_mult": [2.5, 3.0, 3.5],
        "exposure_trend": [0.20, 0.30, 0.40],
    }
