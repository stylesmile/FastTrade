"""示例策略：双均线金叉做多、死叉做空（事件模式，完整反手）。"""

from quant_api import Strategy


class DualMaLongShortStrategy(Strategy):
    """5/20 双均线多空双向。

    金叉时先平空再开多，死叉时先平多再开空。同一根 K 线上的反手由引擎
    "平仓订单优先撮合 + 开仓门控扣减待平仓量"保证，可在同一 tick 完成。

    注意：实盘现货不支持做空，开空分支只在回测/模拟盘（或实盘 dry-run）
    生效；若跑现货实盘，请改用仅做多版本。
    """

    name = "双均线多空双向"
    timeframe = "1h"
    startup_candle_count = 20
    stoploss = 0.04  # 固定止损 -4%，多空双向均生效

    def on_bar(self, api, candles, index):
        """均线金叉/死叉时切换持仓方向。"""
        fast = api.sma(5)
        slow = api.sma(20)
        if index < 1:
            return
        values = [fast[index - 1], fast[index], slow[index - 1], slow[index]]
        if any(value is None for value in values):
            return
        fast_prev, fast_now, slow_prev, slow_now = values
        if fast_prev <= slow_prev and fast_now > slow_now:
            # 金叉：先平空再开多
            api.buycover(reason="ma_golden_cover")
            api.buy(ratio=0.9, reason="ma_golden_long")
            api.log("均线金叉，反手做多")
        elif fast_prev >= slow_prev and fast_now < slow_now:
            # 死叉：先平多再开空
            api.sell(reason="ma_death_sell")
            api.sellshort(ratio=0.3, reason="ma_death_short")
            api.log("均线死叉，反手做空")
