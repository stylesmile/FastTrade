"""黄金期货策略 103：RSI 回归 · 激进版（futures_003 的激进变体）。

⚠️ 风险警告：RSI 周期缩到 7、阈值放宽到 35/65（信号更多）、仓位提到 0.95、
去掉趋势过滤（强趋势中也逆势交易）、放宽止损至 7% 与熔断 35%。
信号多、逆势交易多、回撤更大，只供研究/寻优。稳健版用 futures_003。
"""

from quant_api import Strategy


class GoldRsiAggressiveStrategy(Strategy):
    """RSI 激进版：短周期、宽阈值、满仓，逆势也交易。"""

    name = "黄金103-RSI激进"
    timeframe = "1d"
    startup_candle_count = 20
    stoploss = 0.07
    trailing_stop = 0.05
    max_drawdown = 0.35
    allow_position_add = False

    rsi_period = 7
    oversold = 35
    overbought = 65
    ratio = 0.95
    param_space = {
        "rsi_period": [5, 7, 14],
        "oversold": [30, 35, 40],
        "overbought": [60, 65, 70],
        "ratio": [0.7, 0.95, 1.0],
    }

    def on_bar(self, api, candles, index):
        """RSI 超卖做多、超买做空，回到中位离场；不做趋势过滤（激进）。"""
        rsi_series = api.rsi(self.rsi_period)
        if index < 1:
            return
        rsi = rsi_series[index]
        if rsi is None:
            return
        if rsi <= self.oversold and api.short_qty <= 0 and api.long_qty <= 0:
            api.buycover(reason="gold_rsi_agg_cover")
            api.buy(ratio=self.ratio, reason="gold_rsi_agg_long")
        elif rsi >= self.overbought and api.long_qty <= 0 and api.short_qty <= 0:
            api.sell(reason="gold_rsi_agg_sell")
            api.sellshort(ratio=self.ratio, reason="gold_rsi_agg_short")
        else:
            if api.long_qty > 0 and rsi >= 55:
                api.sell(reason="gold_rsi_agg_exit_long")
            elif api.short_qty > 0 and rsi <= 45:
                api.buycover(reason="gold_rsi_agg_exit_short")
