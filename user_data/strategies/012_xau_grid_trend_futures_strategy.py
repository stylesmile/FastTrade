"""XAU/USDT（黄金）双向趋势网格合约策略（10 倍杠杆）。

币安没有 XAU/USDT 现货/合约；本策略以 PAXG/USDT（Paxos 发行的黄金锚定代币，
1 PAXG ≈ 1 金衡盎司）作为黄金行情代理。数据下载时用 --symbol PAXG/USDT，
回测结果代表黄金代理行情，不能直接等同纽约金现货报价。

基于 _grid_trend_common.GridTrendFuturesBase，参数按黄金低波动、慢趋势特征微调：
- 波动率门槛更低、网格步长更小；
- 目标利润更温和，持仓时间更长。
"""

from _grid_trend_common import GridTrendFuturesBase


class XauGridTrendFuturesStrategy(GridTrendFuturesBase):
    """黄金(PAXG 代理)双向趋势网格：低波动慢趋势，小网格长持有。"""

    name = "双向趋势网格XAU"
    leverage = 10
    vol_min = 0.0015
    vol_max = 0.05
    # 黄金低波动慢趋势：长确认 + 3.5% 止损 + 10% 目标（训练/验证双正）
    slope_lookback = 300
    stoploss = 0.035
    trailing_stop = 0.0  # 关闭移动止损
    target_profit = 0.10
    exposure = 0.25
    grid_step_min = 0.005
    grid_step_max = 0.025
    atr_grid_mult = 1.0
    time_stop_bars = 500
    param_space = {
        "slope_lookback": [200, 300, 400],
        "stoploss": [0.03, 0.035, 0.04],
        "target_profit": [0.08, 0.10, 0.12],
        "exposure": [0.15, 0.25, 0.35],
        "rsi_long": [44, 48, 52],
        "rsi_short": [52, 55, 58],
    }
