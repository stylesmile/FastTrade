"""示例策略：MACD DIF 零轴穿越做多（事件模式，附带固定止损）。"""

from quant_api import Strategy


class MacdZeroCrossStrategy(Strategy):
    """MACD 零轴穿越趋势跟随。

    DIF = EMA12 - EMA26。DIF 站在零轴上方说明短周期动能强于长周期，
    保持做多；跌破零轴说明动能转弱，平多离场。固定止损由类属性 stoploss
    声明，引擎在回测/模拟盘/实盘统一执行，策略内不重复写止损单。

    指标取自 api.ema()，内部只使用当前及之前的收盘价，不存在未来函数。
    """

    name = "MACD零轴穿越"
    timeframe = "1h"
    startup_candle_count = 35
    stoploss = 0.05  # 相对开仓价 -5% 固定止损，由引擎执行

    def on_bar(self, api, candles, index):
        """按 DIF 相对零轴的位置管理多头持仓。"""
        ema_fast = api.ema(12)
        ema_slow = api.ema(26)
        if ema_fast[index] is None or ema_slow[index] is None:
            return
        dif = ema_fast[index] - ema_slow[index]
        # 状态驱动而非只抓"穿越瞬间"：预热结束后 DIF 可能已在零轴上方，
        # 用当前状态判断是否持仓，可避免错过已发生的上穿。
        if dif > 0:
            if api.long_qty <= 0:
                api.buycover(reason="macd_zero_cross_cover")  # 先平掉可能的空单
                api.buy(ratio=0.9, reason="macd_above_zero")
                api.log(f"MACD DIF={dif:.4f} 位于零轴上方，开多")
        elif dif <= 0 and api.long_qty > 0:
            api.sell(reason="macd_below_zero")
            api.log(f"MACD DIF={dif:.4f} 跌破零轴，平多")
