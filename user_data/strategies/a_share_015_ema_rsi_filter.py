"""A股策略 015：EMA 趋势 + RSI 过滤（事件模式，T+1 禁空）。"""

from _ashare_regime import in_uptrend
from quant_api import Strategy


class AShareEmaRsiFilterStrategy(Strategy):
    """价格站上 EMA20 且 RSI 未超买开多，跌破 EMA20 平多；叠加上升趋势过滤减少震荡市假信号。"""

    name = "A-share-015 EMA_RSI过滤"
    timeframe = "1d"
    startup_candle_count = 250
    regime_period = 250
    allow_short = False
    stoploss = 0.07
    trailing_stop = 0.05

    def on_bar(self, api, candles, index):
        if index < self.startup_candle_count:
            return
        ema = api.ema(20)[index]
        rsi = api.rsi(14)[index]
        if ema is None or rsi is None:
            return
        close = candles[index].close
        uptrend = in_uptrend([c.close for c in candles], index, period=self.regime_period)
        if close > ema and 35 < rsi < 70 and api.long_qty <= 0 and uptrend:
            api.buy(ratio=0.95, reason="ashare_ema_rsi_entry")
        elif (close < ema or not uptrend) and api.long_qty > 0:
            api.sell(reason="ashare_ema_rsi_exit")
