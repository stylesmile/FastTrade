"""A股策略 012：MACD 柱由负转正做多（事件模式，T+1 禁空）。"""

from quant_api import Strategy


class AShareMacdHistReversalStrategy(Strategy):
    """MACD 柱由负转正开多，由正转负平多。"""

    name = "A-share-012 MACD柱反转"
    timeframe = "1d"
    startup_candle_count = 35
    allow_short = False
    stoploss = 0.06
    trailing_stop = 0.05

    def on_bar(self, api, candles, index):
        if index < self.startup_candle_count:
            return
        _, _, hist = api.macd()
        h0, h1 = hist[index - 1], hist[index]
        if h0 is None or h1 is None:
            return
        if h0 < 0 <= h1 and api.long_qty <= 0:
            api.buy(ratio=0.95, reason="ashare_macd_hist_up")
        elif h0 > 0 >= h1 and api.long_qty > 0:
            api.sell(reason="ashare_macd_hist_down")
