"""A股策略 005：MACD DIF 上穿 DEA 做多（事件模式，T+1 禁空）。"""

from _ashare_regime import in_uptrend
from quant_api import Strategy


class AShareMacdCrossStrategy(Strategy):
    """DIF 上穿 DEA 开多、下穿平多；仅在上升趋势开仓。"""

    name = "A-share-005 MACD金叉"
    timeframe = "1d"
    startup_candle_count = 250
    regime_period = 250
    allow_short = False
    stoploss = 0.08
    trailing_stop = 0.06

    def on_bar(self, api, candles, index):
        if index < self.startup_candle_count:
            return
        dif, dea, _ = api.macd()
        d0, d1, e0, e1 = dif[index - 1], dif[index], dea[index - 1], dea[index]
        if None in (d0, d1, e0, e1):
            return
        uptrend = in_uptrend([c.close for c in candles], index, period=self.regime_period)
        if d0 <= e0 and d1 > e1 and api.long_qty <= 0 and uptrend:
            api.buy(ratio=0.95, reason="ashare_macd_golden")
        elif (d0 >= e0 and d1 < e1 or not uptrend) and api.long_qty > 0:
            api.sell(reason="ashare_macd_death")
