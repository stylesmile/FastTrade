"""A股策略 014：布林带收窄后突破（事件模式，T+1 禁空）。"""

from quant_api import Strategy


class AShareBollSqueezeStrategy(Strategy):
    """带宽处于低位后向上突破开多，回落中轨平多。"""

    name = "A-share-014 布林收窄突破"
    timeframe = "1d"
    startup_candle_count = 25
    allow_short = False
    stoploss = 0.07

    def on_bar(self, api, candles, index):
        if index < self.startup_candle_count:
            return
        mid, upper, lower = api.bollinger(20, 2.0)
        m, u, lo = mid[index], upper[index], lower[index]
        pm, pu, pl = mid[index - 5], upper[index - 5], lower[index - 5]
        if None in (m, u, lo, pm, pu, pl):
            return
        width, prev_width = u - lo, pu - pl
        if prev_width <= 0:
            return
        close = candles[index].close
        if width < prev_width * 0.8 and close > u and api.long_qty <= 0:
            api.buy(ratio=0.95, reason="ashare_boll_squeeze_break")
        elif close < m and api.long_qty > 0:
            api.sell(reason="ashare_boll_squeeze_exit")
