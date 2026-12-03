"""A股策略 017：价格 Z-Score 均值回归（事件模式，T+1 禁空）。"""

from quant_api import Strategy


class AShareZscoreReversionStrategy(Strategy):
    """价格偏离 20 日均线超过 -2 倍标准差开多，回归均线平多。"""

    name = "A-share-017 Zscore回归"
    timeframe = "1d"
    startup_candle_count = 20
    allow_short = False
    stoploss = 0.06

    def on_bar(self, api, candles, index):
        if index < self.startup_candle_count:
            return
        ma = api.sma(20)[index]
        sd = api.stddev(20)[index]
        if ma is None or sd is None or sd <= 0:
            return
        close = candles[index].close
        z = (close - ma) / sd
        if z < -2.0 and api.long_qty <= 0:
            api.buy(ratio=0.9, reason="ashare_zscore_low")
        elif z >= 0 and api.long_qty > 0:
            api.sell(reason="ashare_zscore_revert")
