"""BTC/USDT 双向趋势网格合约策略（10 倍杠杆）。

基于 _grid_trend_common.GridTrendFuturesBase，参数按 BTC 波动特征微调：
- BTC 趋势性强、假突破相对少，使用较宽的波动区间与较高的目标利润；
- XAU 代理为 PAXG（锚定黄金），ETH 参数见各自文件。
"""

from _grid_trend_common import GridTrendFuturesBase


class BtcGridTrendFuturesStrategy(GridTrendFuturesBase):
    """BTC 双向趋势网格：牛市回踩做多、熊市反弹做空，ATR 网格加仓。"""

    name = "双向趋势网格BTC"
    leverage = 10
    vol_min = 0.003
    vol_max = 0.08
    slope_lookback = 200  # 长趋势确认
    stoploss = 0.04
    trailing_stop = 0.0  # 关闭移动止损：避免截断利润
    target_profit = 0.12  # 可达止盈（训练/验证双正）
    exposure = 0.25
    param_space = {
        "slope_lookback": [120, 200, 300],
        "stoploss": [0.03, 0.04, 0.05],
        "target_profit": [0.08, 0.12, 0.16],
        "exposure": [0.15, 0.25, 0.35],
        "rsi_long": [42, 48, 54],
        "rsi_short": [50, 55, 60],
    }
