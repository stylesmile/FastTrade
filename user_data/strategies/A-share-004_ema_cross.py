"""A股策略 004：EMA 金叉做多（事件模式，T+1 禁空）。"""

from quant_api import Strategy


class AShareEmaCrossStrategy(Strategy):
    """5/20 EMA 金叉开多、死叉平多。"""

    name = "A-share-004 EMA金叉"
    timeframe = "1d"
    startup_candle_count = 20
    allow_short = False
    stoploss = 0.08

    def on_bar(self, api, candles, index):
        if index < self.startup_candle_count:
            return
        fast, slow = api.ema(5), api.ema(20)
        f0, f1, s0, s1 = fast[index - 1], fast[index], slow[index - 1], slow[index]
        if None in (f0, f1, s0, s1):
            return
        if f0 <= s0 and f1 > s1 and api.long_qty <= 0:
            api.buy(ratio=0.95, reason="ashare_ema_golden")
        elif f0 >= s0 and f1 < s1 and api.long_qty > 0:
            api.sell(reason="ashare_ema_death")
