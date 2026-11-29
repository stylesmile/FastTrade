"""A股策略 010：ATR 波动突破做多（事件模式，T+1 禁空）。"""

from quant_api import Strategy


class AShareAtrBreakoutStrategy(Strategy):
    """收盘突破 20 日高点 + ATR 过滤后开多。"""

    name = "A-share-010 ATR波动突破"
    timeframe = "1d"
    startup_candle_count = 25
    allow_short = False
    stoploss = 0.07

    def on_bar(self, api, candles, index):
        if index < self.startup_candle_count:
            return
        atr_list = api.atr(14)
        atr_val = atr_list[index] if atr_list else None
        if atr_val is None or atr_val <= 0:
            return
        window = candles[index - 20:index]
        high = max(c.high for c in window)
        close = candles[index].close
        if close >= high + 0.5 * atr_val and api.long_qty <= 0:
            api.buy(ratio=0.9, reason="ashare_atr_breakout")
        ma10 = api.sma(10)[index]
        if ma10 is None:
            return
        if api.long_qty > 0 and close < ma10:
            api.sell(reason="ashare_atr_exit")
