"""web3_030 BTC 市场状态自适应策略（1h，10 倍杠杆）。

与 028/029 共用基类；BTC 1h 最拥挤，趋势态门槛最高，只在强趋势才做，
震荡态收窄到 RSI 极端 + 布林轨才做均值回归，避免被手续费吃掉。
"""
from _regime_adaptive_base import RegimeAdaptiveBase


class BtcRegimeAdaptiveStrategy(RegimeAdaptiveBase):
    """BTC 自适应策略（最保守参数）。"""

    name = "web3_030-BTC状态自适应"
    # 5 年实证：BTC 1h 趋势态为负期望（-10433），震荡态正期望（+8606）
    # → 识别到趋势时观望，只做均值回归；trend_enabled 是为此新增的基类开关。
    # 5 年实证（多尺度趋势版）：保留做空、关闭趋势反转离场 → +5.0%、回撤 11~16%
    # 若关闭做空反而不利于对冲震荡段，故 allow_short 保持 True。
    allow_short = True
    trend_enabled = True
    trend_exit_enabled = False
    regime_high = 0.75
    chandelier_mult = 10.0
    exposure_trend = 0.20
    exposure_range = 0.20
    stoploss = 0.10
    regime_low = 0.35
    rsi_oversold = 30
    rsi_overbought = 70
    param_space = {
        "regime_high": [0.60, 0.65, 0.70],
        "regime_low": [0.30, 0.35, 0.40],
        "chandelier_mult": [2.5, 3.0, 3.5],
        "exposure_trend": [0.18, 0.22, 0.30],
    }
