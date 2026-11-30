"""示例策略：唐奇安通道突破 + 量能确认（事件模式，附带移动止损）。"""

from quant_api import Strategy


class DonchianBreakoutStrategy(Strategy):
    """20 根唐奇安通道突破。

    收盘价突破过去 20 根（不含当前）的最高价，且成交量高于过去 20 根均量的
    1.3 倍时开多；跌破过去 20 根的最低价时平多。通道刻意不含当前 K 线，
    避免用当前高点抬高上轨造成自我确认。移动止损由类属性声明，交给引擎执行。
    """

    name = "唐奇安通道突破"
    timeframe = "4h"
    startup_candle_count = 20
    trailing_stop = 0.04  # 持仓期最高价回撤 4% 离场

    WINDOW = 20  # 通道回看根数
    VOLUME_FACTOR = 1.3  # 量能确认倍数

    def on_bar(self, api, candles, index):
        """放量突破上轨开多、跌破下轨平多。"""
        if index < self.WINDOW:
            return
        history = candles[index - self.WINDOW : index]
        highest = max(candle.high for candle in history)
        lowest = min(candle.low for candle in history)
        avg_volume = sum(candle.volume for candle in history) / self.WINDOW
        price = api.bar_close
        if price > highest and candles[index].volume > avg_volume * self.VOLUME_FACTOR:
            api.buycover(reason="donchian_cover")
            api.buy(ratio=0.9, reason="donchian_breakout")
            api.log(f"放量突破通道上轨 {highest:.2f}，开多")
        elif price < lowest and api.long_qty > 0:
            api.sell(reason="donchian_breakdown")
            api.log(f"跌破通道下轨 {lowest:.2f}，平多")
