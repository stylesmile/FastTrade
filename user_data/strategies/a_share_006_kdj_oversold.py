"""A股策略 006：KDJ 超卖回升做多（事件模式，T+1 禁空）。"""

from quant_api import Strategy


class AShareKdjOversoldStrategy(Strategy):
    """J 值从超卖区回升开多，J 超买回落平多。"""

    name = "A-share-006 KDJ超卖回升"
    timeframe = "1d"
    startup_candle_count = 15
    allow_short = False
    stoploss = 0.06

    def on_bar(self, api, candles, index):
        if index < self.startup_candle_count:
            return
        _, _, j = api.kdj()
        j0, j1 = j[index - 1], j[index]
        if j0 is None or j1 is None:
            return
        if j0 < 20 and j1 >= 20 and api.long_qty <= 0:
            api.buy(ratio=0.9, reason="ashare_kdj_oversold")
        elif j1 > 90 and api.long_qty > 0:
            api.sell(reason="ashare_kdj_overbought")
