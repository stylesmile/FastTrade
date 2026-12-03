"""A股策略 008：RSI 超卖 + 均线之上双确认（事件模式，T+1 禁空）。"""

from quant_api import Strategy


class AShareRsiMaConfirmStrategy(Strategy):
    """RSI 从超卖回升且收盘站上 20 日均线才开多。"""

    name = "A-share-008 RSI均线双确认"
    timeframe = "1d"
    startup_candle_count = 20
    allow_short = False
    stoploss = 0.06

    def on_bar(self, api, candles, index):
        if index < self.startup_candle_count:
            return
        rsi = api.rsi(14)
        ma = api.sma(20)
        r0, r1, m = rsi[index - 1], rsi[index], ma[index]
        if r0 is None or r1 is None or m is None:
            return
        close = candles[index].close
        if r0 < 35 and r1 >= 35 and close > m and api.long_qty <= 0:
            api.buy(ratio=0.9, reason="ashare_rsi_ma_confirm")
        elif close < m and api.long_qty > 0:
            api.sell(reason="ashare_rsi_ma_exit")
