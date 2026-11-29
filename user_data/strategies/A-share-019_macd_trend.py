"""A股策略 019：MACD 趋势跟随（事件模式，T+1 禁空）。"""

from quant_api import Strategy


class AShareMacdTrendStrategy(Strategy):
    """DIF>0 且 DIF>DEA 持有，DIF<DEA 平仓。"""

    name = "A-share-019 MACD趋势跟随"
    timeframe = "1d"
    startup_candle_count = 35
    allow_short = False
    stoploss = 0.08
    max_drawdown = 0.25

    def on_bar(self, api, candles, index):
        if index < self.startup_candle_count:
            return
        dif, dea, _ = api.macd()
        d, e = dif[index], dea[index]
        if d is None or e is None:
            return
        if d > 0 and d > e and api.long_qty <= 0:
            api.buy(ratio=0.95, reason="ashare_macd_trend_entry")
        elif d < e and api.long_qty > 0:
            api.sell(reason="ashare_macd_trend_exit")
