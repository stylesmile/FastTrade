"""A股策略 019：MACD 趋势跟随（事件模式，T+1 禁空）。"""

from _ashare_regime import in_uptrend
from quant_api import Strategy


class AShareMacdTrendStrategy(Strategy):
    """DIF>0 且 DIF>DEA 持有，DIF<DEA 平仓；仅在上升趋势开仓。"""

    name = "A-share-019 MACD趋势跟随"
    timeframe = "1d"
    startup_candle_count = 120
    regime_period = 120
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
        uptrend = in_uptrend([c.close for c in candles], index, period=self.regime_period)
        if d > 0 and d > e and api.long_qty <= 0 and uptrend:
            api.buy(ratio=0.95, reason="ashare_macd_trend_entry")
        elif (d < e or not uptrend) and api.long_qty > 0:
            api.sell(reason="ashare_macd_trend_exit")
