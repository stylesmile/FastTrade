"""A股策略 020：三指标共振做多（事件模式，T+1 禁空）。"""

from quant_api import Strategy


class AShareConfluenceStrategy(Strategy):
    """均线金叉 + MACD 柱为正 + RSI 回升，三者共振开多。"""

    name = "A-share-020 多指标共振"
    timeframe = "1d"
    startup_candle_count = 35
    allow_short = False
    stoploss = 0.07
    trailing_stop = 0.05

    def on_bar(self, api, candles, index):
        if index < self.startup_candle_count:
            return
        f0, f1 = api.sma(5)[index - 1], api.sma(5)[index]
        s0, s1 = api.sma(20)[index - 1], api.sma(20)[index]
        _, _, hist = api.macd()
        h = hist[index]
        r0, r1 = api.rsi(14)[index - 1], api.rsi(14)[index]
        if None in (f0, f1, s0, s1, h, r0, r1):
            return
        golden = f0 <= s0 and f1 > s1
        if golden and h > 0 and r0 < r1 and api.long_qty <= 0:
            api.buy(ratio=0.95, reason="ashare_confluence_entry")
        elif f1 < s1 and api.long_qty > 0:
            api.sell(reason="ashare_confluence_exit")
