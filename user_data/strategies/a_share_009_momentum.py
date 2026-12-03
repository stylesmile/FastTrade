"""A股策略 009：N 日动量突破做多（事件模式，T+1 禁空）。"""

from quant_api import Strategy


class AShareMomentumBreakoutStrategy(Strategy):
    """收盘创 20 日新高开多，跌破 10 日均线平多。"""

    name = "A-share-009 动量突破"
    timeframe = "1d"
    startup_candle_count = 20
    allow_short = False
    stoploss = 0.08
    trailing_stop = 0.05

    def on_bar(self, api, candles, index):
        if index < self.startup_candle_count:
            return
        window = candles[index - 20:index]
        highest = max(c.high for c in window)
        ma10 = api.sma(10)[index]
        if ma10 is None:
            return
        close = candles[index].close
        if close > highest and api.long_qty <= 0:
            api.buy(ratio=0.95, reason="ashare_momentum_breakout")
        elif close < ma10 and api.long_qty > 0:
            api.sell(reason="ashare_momentum_exit")
