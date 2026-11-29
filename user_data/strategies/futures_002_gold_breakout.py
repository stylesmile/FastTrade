"""黄金期货策略 002：唐奇安通道突破 + 量能确认（事件模式，仅做多）。

用于 COMEX 黄金主连日线（GC00Y）。黄金 7 年长牛（买入持有约 +150%），
逆势做空会严重拖累，故本策略只做多：放量突破过去 N 根通道上轨开多，
动能衰竭（跌破近 N 根低点）离场。
"""

from quant_api import Strategy


class GoldBreakoutStrategy(Strategy):
    """通道突破做多：放量上破上轨入场，跌破近期低点离场，不做空。"""

    name = "黄金002-通道突破"
    timeframe = "1d"
    startup_candle_count = 40
    stoploss = 0.06
    trailing_stop = 0.05
    max_drawdown = 0.20
    allow_position_add = False

    window = 20
    volume_factor = 1.2
    ratio = 0.8
    exit_bars = 5  # 入场后跌破近 N 根低点即离场（动能衰竭）
    param_space = {
        "window": [10, 20, 40],
        "volume_factor": [1.0, 1.2, 1.5],
        "ratio": [0.6, 0.8, 0.95],
        "exit_bars": [3, 5, 10],
    }

    def on_bar(self, api, candles, index):
        """放量突破上轨开多；跌破近期低点离场。黄金长期上行，不做空。"""
        if index < self.window:
            return
        history = candles[index - self.window : index]  # 不含当前，避免自我确认
        highest = max(c.high for c in history)
        avg_volume = sum(c.volume for c in history) / self.window
        price = api.bar_close
        if candles[index].volume > avg_volume * self.volume_factor and price > highest:
            api.buy(ratio=self.ratio, reason="gold_breakout_long")
        elif api.long_qty > 0:
            recent_low = min(c.close for c in candles[max(0, index - self.exit_bars) : index + 1])
            if price < recent_low:
                api.sell(reason="gold_breakout_exit")
