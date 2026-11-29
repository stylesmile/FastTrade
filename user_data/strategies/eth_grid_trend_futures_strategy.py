"""ETH/USDT 双向趋势网格合约策略（10 倍杠杆）。

基于 _grid_trend_common.GridTrendFuturesBase，参数按 ETH 波动特征微调：
ETH 波动通常高于 BTC，放宽波动上限、提高网格步长与目标利润以过滤噪音。
"""

from _grid_trend_common import GridTrendFuturesBase


class EthGridTrendFuturesStrategy(GridTrendFuturesBase):
    """ETH 双向趋势网格：牛市回踩做多、熊市反弹做空，ATR 网格加仓。"""

    name = "双向趋势网格ETH"
    leverage = 10
    vol_min = 0.004
    vol_max = 0.10
    slope_lookback = 300  # ETH 噪音更大，需更长趋势确认
    stoploss = 0.03
    trailing_stop = 0.0  # 关闭移动止损
    target_profit = 0.06  # ETH 波动大，较短目标更易触发（训练/验证双正）
    exposure = 0.25
    grid_step_min = 0.010
    grid_step_max = 0.045
    param_space = {
        "slope_lookback": [200, 300, 400],
        "stoploss": [0.025, 0.03, 0.04],
        "target_profit": [0.05, 0.06, 0.08],
        "exposure": [0.15, 0.25, 0.35],
        "rsi_long": [42, 48, 54],
        "rsi_short": [50, 55, 60],
    }
