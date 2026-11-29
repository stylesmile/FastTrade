"""黄金期货策略 003：RSI 均值回归（事件模式，多空双向）。

用于 COMEX 黄金主连日线。RSI 超卖做多、超买做空，回到中位 50 附近平仓，
配合布林带过滤趋势行情中的假回归。
"""

from quant_api import Strategy


class GoldRsiReversionStrategy(Strategy):
    """RSI 超卖做多、超买做空，回归中位离场；强趋势中不逆势。"""

    name = "黄金003-RSI回归"
    timeframe = "1d"
    startup_candle_count = 40
    stoploss = 0.04
    trailing_stop = 0.03
    max_drawdown = 0.15
    allow_position_add = False

    rsi_period = 14
    oversold = 30
    overbought = 70
    ratio = 0.7
    param_space = {
        "rsi_period": [7, 14, 21],
        "oversold": [25, 30, 35],
        "overbought": [65, 70, 75],
        "ratio": [0.5, 0.7, 0.9],
    }

    def on_bar(self, api, candles, index):
        """RSI 极值入场，回到 50 离场；EMA 斜率过滤强趋势。"""
        rsi_series = api.rsi(self.rsi_period)
        ema_fast = api.ema(20)
        ema_slow = api.ema(60)
        if index < 1:
            return
        rsi = rsi_series[index]
        ef, es = ema_fast[index], ema_slow[index]
        if rsi is None or ef is None or es is None:
            return
        uptrend = ef > es  # 多头趋势中不做空
        downtrend = ef < es  # 空头趋势中不做多
        if rsi <= self.oversold and not downtrend and api.long_qty <= 0:
            api.buycover(reason="gold_rsi_cover")
            api.buy(ratio=self.ratio, reason="gold_rsi_long")
        elif rsi >= self.overbought and not uptrend and api.short_qty <= 0:
            api.sell(reason="gold_rsi_sell")
            api.sellshort(ratio=self.ratio, reason="gold_rsi_short")
        else:
            if api.long_qty > 0 and rsi >= 55:
                api.sell(reason="gold_rsi_exit_long")
            elif api.short_qty > 0 and rsi <= 45:
                api.buycover(reason="gold_rsi_exit_short")
