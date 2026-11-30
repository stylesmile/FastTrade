"""示例策略：信号模式均线多空（freqtrade 风格信号列）。"""

from quant_api import Strategy
from quant_api import sma as sma_values


class SignalMaLongShortStrategy(Strategy):
    """信号模式双向上反手。

    与事件模式不同，这里不直接调用下单接口，而是给每根 K 线输出信号列：
    - 开仓：1=开多，-1=开空，0=无；
    - 平仓：1=平多，-1=平空，0=无。

    引擎只读取当前下标的信号，且平仓优先于开仓，因此上穿时会在同一根
    K 线上先平空再开多，下穿时先平多再开空。数列只算到当前下标，
    不读取未来 K 线。
    """

    name = "信号均线多空"
    timeframe = "1h"
    startup_candle_count = 20

    PERIOD = 20  # 均线窗口

    def _signals(self, candles):
        """返回当前 K 线的方向：1=上穿、-1=下穿、0=无。"""
        signals = [0] * len(candles)
        if len(candles) < self.PERIOD + 1:
            return signals
        closes = [candle.close for candle in candles]
        values = sma_values(closes, self.PERIOD)
        if values[-1] is None or values[-2] is None:
            return signals
        if closes[-1] > values[-1] and closes[-2] <= values[-2]:
            signals[-1] = 1
        elif closes[-1] < values[-1] and closes[-2] >= values[-2]:
            signals[-1] = -1
        return signals

    def populate_entry_trend(self, candles, metadata):
        """上穿给开多(1)，下穿给开空(-1)。"""
        return self._signals(candles)

    def populate_exit_trend(self, candles, metadata):
        """上穿给平空(-1)，下穿给平多(1)，与开仓信号同根生效。"""
        signals = self._signals(candles)
        return [-value for value in signals]
