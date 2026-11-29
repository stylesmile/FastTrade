"""A股策略 007：布林下轨反弹做多（事件模式，T+1 禁空）。"""

from quant_api import Strategy


class AShareBollLowerBounceStrategy(Strategy):
    """收盘触及下轨后回升开多，回到中轨平多。"""

    name = "A-share-007 布林下轨反弹"
    timeframe = "1d"
    startup_candle_count = 20
    allow_short = False
    stoploss = 0.06
    max_drawdown = 0.2

    def on_bar(self, api, candles, index):
        if index < self.startup_candle_count:
            return
        mid, _, lower = api.bollinger(20, 2.0)
        close = candles[index].close
        prev_close = candles[index - 1].close
        m, lo = mid[index], lower[index]
        if m is None or lo is None:
            return
        if prev_close <= lo and close > lo and api.long_qty <= 0:
            api.buy(ratio=0.9, reason="ashare_boll_lower_bounce")
        elif close >= m and api.long_qty > 0:
            api.sell(reason="ashare_boll_mid_exit")
