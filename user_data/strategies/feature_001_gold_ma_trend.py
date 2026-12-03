"""黄金期货策略 001：双均线趋势跟随（事件模式，仅做多）。

用于 COMEX 黄金主连日线（GC00Y）。黄金 7 年长牛，逆势做空拖累明显，
本策略只做多：快线上穿慢线（金叉）开多，死叉平多。风控交给引擎统一执行。
"""

from quant_api import Strategy


class GoldMaTrendStrategy(Strategy):
    """双均线趋势做多：金叉开多、死叉平多，不做空。"""

    name = "黄金001-双均线趋势"
    timeframe = "1d"
    startup_candle_count = 60
    stoploss = 0.05
    trailing_stop = 0.04
    max_drawdown = 0.20
    allow_position_add = False

    fast = 20
    slow = 60
    ratio = 0.85
    param_space = {
        "fast": [10, 20, 30],
        "slow": [50, 60, 90],
        "ratio": [0.6, 0.85, 0.95],
    }

    def on_bar(self, api, candles, index):
        """金叉开多、死叉平多。黄金长期上行，不做空。"""
        fast_series = api.sma(self.fast)
        slow_series = api.sma(self.slow)
        if index < 1:
            return
        fast_now, fast_prev = fast_series[index], fast_series[index - 1]
        slow_now, slow_prev = slow_series[index], slow_series[index - 1]
        if any(v is None for v in (fast_now, fast_prev, slow_now, slow_prev)):
            return
        # 注意：不能在金叉/死叉处用"均线间距过小"过滤震荡——交叉瞬间两线必然接近，
        # 该条件会误杀几乎所有信号（实测 16 次金叉只剩 2 笔成交）。
        golden_cross = fast_prev <= slow_prev and fast_now > slow_now
        death_cross = fast_prev >= slow_prev and fast_now < slow_now
        if golden_cross and api.long_qty <= 0:
            api.buy(ratio=self.ratio, reason="gold_ma_long")
        elif death_cross and api.long_qty > 0:
            api.sell(reason="gold_ma_exit")
