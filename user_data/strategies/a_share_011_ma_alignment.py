"""A股策略 011：均线多头排列做多（事件模式，T+1 禁空）。"""

from _ashare_regime import in_uptrend
from quant_api import Strategy


class AShareMaAlignmentStrategy(Strategy):
    """5>10>20 多头排列开多，跌破 20 日线平多；仅在上升趋势开仓。"""

    name = "A-share-011 均线多头排列"
    timeframe = "1d"
    startup_candle_count = 250
    regime_period = 250
    allow_short = False
    stoploss = 0.07

    def on_bar(self, api, candles, index):
        if index < self.startup_candle_count:
            return
        m5, m10, m20 = api.sma(5)[index], api.sma(10)[index], api.sma(20)[index]
        if None in (m5, m10, m20):
            return
        close = candles[index].close
        uptrend = in_uptrend([c.close for c in candles], index, period=self.regime_period)
        if m5 > m10 > m20 and close > m5 and api.long_qty <= 0 and uptrend:
            api.buy(ratio=0.95, reason="ashare_ma_alignment")
        elif (close < m20 or not uptrend) and api.long_qty > 0:
            api.sell(reason="ashare_ma_alignment_exit")
