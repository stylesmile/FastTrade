"""A股策略 018：双均线 + ATR 波动止损（事件模式，T+1 禁空）。"""

from _ashare_regime import in_uptrend
from quant_api import Strategy


class AShareDualMaAtrStrategy(Strategy):
    """5/20 金叉开多，ATR 动态仓位；仅在上升趋势开仓。"""

    name = "A-share-018 双均线ATR止损"
    timeframe = "1d"
    startup_candle_count = 250
    regime_period = 250
    allow_short = False
    stoploss = 0.08

    def on_bar(self, api, candles, index):
        if index < self.startup_candle_count:
            return
        f0, f1 = api.sma(5)[index - 1], api.sma(5)[index]
        s0, s1 = api.sma(20)[index - 1], api.sma(20)[index]
        if None in (f0, f1, s0, s1):
            return
        uptrend = in_uptrend([c.close for c in candles], index, period=self.regime_period)
        if f0 <= s0 and f1 > s1 and api.long_qty <= 0 and uptrend:
            # ATR 仅用于波动确认（高波动时减仓）| ATR for volatility sizing
            atr_list = api.atr(14)
            atr_val = atr_list[index] if atr_list else None
            ratio = 0.7 if atr_val and atr_val > candles[index].close * 0.03 else 0.95
            api.buy(ratio=ratio, reason="ashare_dual_ma_atr")
        elif (f0 >= s0 and f1 < s1 or not uptrend) and api.long_qty > 0:
            api.sell(reason="ashare_dual_ma_atr_exit")
