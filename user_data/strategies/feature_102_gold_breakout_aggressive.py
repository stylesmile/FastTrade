"""黄金期货策略 102：通道突破 · 激进版（futures_002 的激进变体）。

⚠️ 风险警告：通道窗口从 20 缩到 10、量能门槛降到 1.0、仓位提到 0.95、
离场更慢（exit_bars=10）、止损放宽到 9%、熔断 40%。信号更多、单笔更大、
回撤更高，只供研究/寻优。稳健版用 futures_002。
"""

from quant_api import Strategy


class GoldBreakoutAggressiveStrategy(Strategy):
    """通道突破激进版：短通道、低量能门槛、满仓做多，慢离场。"""

    name = "黄金102-通道突破激进"
    timeframe = "1d"
    startup_candle_count = 20
    stoploss = 0.09
    trailing_stop = 0.07
    max_drawdown = 0.40
    allow_position_add = False

    window = 10
    volume_factor = 1.0
    ratio = 0.95
    exit_bars = 10
    param_space = {
        "window": [5, 10, 20],
        "volume_factor": [1.0, 1.1, 1.3],
        "ratio": [0.85, 0.95, 1.0],
        "exit_bars": [5, 10, 20],
    }

    def on_bar(self, api, candles, index):
        """放量（低门槛）突破短通道上轨满仓做多，跌破近 N 根低点离场。"""
        if index < self.window:
            return
        history = candles[index - self.window : index]
        highest = max(c.high for c in history)
        avg_volume = sum(c.volume for c in history) / self.window
        price = api.bar_close
        if candles[index].volume > avg_volume * self.volume_factor and price > highest:
            api.buy(ratio=self.ratio, reason="gold_breakout_aggressive_long")
        elif api.long_qty > 0:
            recent_low = min(c.close for c in candles[max(0, index - self.exit_bars) : index + 1])
            if price < recent_low:
                api.sell(reason="gold_breakout_aggressive_exit")
