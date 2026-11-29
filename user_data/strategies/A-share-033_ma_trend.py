"""A股策略 033：双均线趋势（事件模式，T+1 做多，不做空）。"""

from quant_api import Strategy


class AShareMaTrendStrategy(Strategy):
    """5/20 日均线金叉开多、死叉平多；A股仅做多、不做空。"""

    name = "A-share-033 均线趋势"
    timeframe = "1d"
    startup_candle_count = 20
    allow_short = False  # A股 T+1，禁止融券做空 | A-share long only
    stoploss = 0.08  # 8% 固定止损 | Fixed stop
    max_drawdown = 0.2  # 净值回撤熔断 | Drawdown breaker

    def on_bar(self, api, candles, index):
        """逐根判断均线交叉，仅做多。"""
        if index < self.startup_candle_count:
            return
        fast = api.sma(5)
        slow = api.sma(20)
        values = [fast[index - 1], fast[index], slow[index - 1], slow[index]]
        if any(v is None for v in values):
            return
        fast_prev, fast_now, slow_prev, slow_now = values
        if fast_prev <= slow_prev and fast_now > slow_now:
            if api.long_qty <= 0:
                api.buy(ratio=0.95, reason="ashare_ma_golden")
                api.log("A股均线金叉，开多")
        elif fast_prev >= slow_prev and fast_now < slow_now:
            if api.long_qty > 0:
                api.sell(reason="ashare_ma_death")
                api.log("A股均线死叉，平多")
