"""示例策略：均线趋势 + 风控三件套（事件模式）。"""

from quant_api import Strategy


class RiskManagedTrendStrategy(Strategy):
    """风控契约演示策略。

    信号本身很朴素：收盘价站上 20 日均线做多，跌破则平多。
    重点在三项风控以类属性声明，引擎在回测/模拟盘/实盘统一执行，
    策略无需自己写止损或熔断逻辑：

    - stoploss：相对开仓价的固定止损；
    - trailing_stop：从持仓期最高价回撤的移动止损；
    - max_drawdown：净值从峰值回撤触发熔断，停止开新仓。
    """

    name = "风控趋势跟随"
    timeframe = "1h"
    startup_candle_count = 20
    stoploss = 0.05  # 固定止损 -5%
    trailing_stop = 0.03  # 移动止损：峰值回撤 3%
    max_drawdown = 0.15  # 净值回撤 15% 熔断

    def on_bar(self, api, candles, index):
        """价格站上均线开多、跌破平多，风控交给引擎。"""
        ma = api.sma(20)
        if ma[index] is None:
            return
        price = api.bar_close
        if price > ma[index] and api.long_qty <= 0:
            api.buy(ratio=0.9, reason="trend_above_ma")
            api.log("价格站上 MA20，开多")
        elif price < ma[index] and api.long_qty > 0:
            api.sell(reason="trend_below_ma")
            api.log("价格跌破 MA20，平多")
