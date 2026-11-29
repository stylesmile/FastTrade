"""A股策略 035：布林带突破（事件模式，T+1 做多，不做空）。"""

from quant_api import Strategy


class AShareBollingerBreakoutStrategy(Strategy):
    """收盘上破布林上轨开多，回落中轨平多；A股仅做多。"""

    name = "A-share-035 布林突破"
    timeframe = "1d"
    startup_candle_count = 20
    allow_short = False  # A股禁止做空 | Long only
    stoploss = 0.07
    max_drawdown = 0.25

    def on_bar(self, api, candles, index):
        """突破上轨开多、回落中轨平多。"""
        if index < self.startup_candle_count:
            return
        mid, upper, lower = api.bollinger(20, 2.0)
        close = candles[index].close
        cur_mid, cur_upper = mid[index], upper[index]
        if cur_mid is None or cur_upper is None:
            return
        if close > cur_upper and api.long_qty <= 0:
            api.buy(ratio=0.95, reason="ashare_boll_breakout")
            api.log(f"A股收盘({close:.2f})上破布林上轨({cur_upper:.2f})，开多")
        elif close < cur_mid and api.long_qty > 0:
            api.sell(reason="ashare_boll_revert")
            api.log(f"A股收盘({close:.2f})回落布林中轨({cur_mid:.2f})，平多")
