"""黄金期货策略 101：双均线趋势 · 激进版（futures_001 的激进变体）。

⚠️ 风险警告：本策略把仓位从 0.85 提到 0.95、缩短均线（10/40）提高交易频率，
并放宽固定止损至 8%、移动止损 6%、回撤熔断 35%。收益与回撤都会显著放大，
只供研究/寻优；不建议直接实盘。稳健版用 futures_001。
"""

from quant_api import Strategy


class GoldMaTrendAggressiveStrategy(Strategy):
    """双均线趋势激进版：快线金叉满仓做多，死叉离场，风控放宽。"""

    name = "黄金101-双均线激进"
    timeframe = "1d"
    startup_candle_count = 40
    stoploss = 0.08
    trailing_stop = 0.06
    max_drawdown = 0.35
    allow_position_add = False

    fast = 10
    slow = 40
    ratio = 0.95
    param_space = {
        "fast": [5, 10, 20],
        "slow": [20, 40, 60],
        "ratio": [0.85, 0.95, 1.0],
    }

    def on_bar(self, api, candles, index):
        """金叉满仓开多、死叉平多；黄金长期上行，不做空。"""
        fast_series = api.sma(self.fast)
        slow_series = api.sma(self.slow)
        if index < 1:
            return
        fast_now, fast_prev = fast_series[index], fast_series[index - 1]
        slow_now, slow_prev = slow_series[index], slow_series[index - 1]
        if any(v is None for v in (fast_now, fast_prev, slow_now, slow_prev)):
            return
        if fast_prev <= slow_prev and fast_now > slow_now and api.long_qty <= 0:
            api.buy(ratio=self.ratio, reason="gold_ma_aggressive_long")
        elif fast_prev >= slow_prev and fast_now < slow_now and api.long_qty > 0:
            api.sell(reason="gold_ma_aggressive_exit")
