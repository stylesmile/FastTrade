"""A股策略 013：价格在区间低位买入、高位卖出（事件模式，T+1 禁空）。"""

from quant_api import Strategy


class ASharePricePositionStrategy(Strategy):
    """收盘低于 20 日区间 20% 分位开多，高于 80% 分位平多。"""

    name = "A-share-013 价格位置回归"
    timeframe = "1d"
    startup_candle_count = 20
    allow_short = False
    stoploss = 0.06

    def on_bar(self, api, candles, index):
        if index < self.startup_candle_count:
            return
        window = candles[index - 20:index]
        lo = min(c.low for c in window)
        hi = max(c.high for c in window)
        if hi <= lo:
            return
        close = candles[index].close
        pos = (close - lo) / (hi - lo)
        if pos < 0.2 and api.long_qty <= 0:
            api.buy(ratio=0.9, reason="ashare_price_low")
        elif pos > 0.8 and api.long_qty > 0:
            api.sell(reason="ashare_price_high")
