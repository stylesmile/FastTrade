"""014 通道突破追踪策略（1h 合约，10 倍杠杆）。

参考海龟交易法则 + Freqtrade ATR 动态止损：
- 收盘上破过去 N 根最高价且 EMA 多头排列 → 开多；下破最低价且空头排列 → 开空；
- 目标止盈 + 盈利回吐保护，让盈利单奔跑（替代固定移动止损）。
"""
from _momentum_common import MomentumBase


class ChannelBreakoutStrategy(MomentumBase):
    """Donchian 通道突破 + EMA 过滤，双向。"""

    name = "014-通道突破追踪"
    startup_candle_count = 60

    ema_fast = 10
    ema_slow = 30
    rsi_period = 14
    breakout_window = 20

    stoploss = 0.04
    target_profit = 0.18   # 寻优：更高目标，拉大盈亏比
    stop_profit_ratio = 0.6
    exposure = 0.30

    param_space = {
        "breakout_window": [10, 20, 30],
        "ema_fast": [5, 10, 20],
        "ema_slow": [20, 30, 60],
        "target_profit": [0.05, 0.08, 0.12],
        "exposure": [0.2, 0.3, 0.4],
    }

    def _entry_signal(self, index: int, price: float) -> str | None:
        window = max(int(self.breakout_window), 2)
        if index < window:
            return None
        # 只取当前之前的历史 K 线（不含当前），无未来函数
        highs = [c.high for c in self._candles[index - window:index]]
        lows = [c.low for c in self._candles[index - window:index]]
        hi, lo = max(highs), min(lows)
        fast = self._at(self._ind["ema_fast"], index)
        slow = self._at(self._ind["ema_slow"], index)
        if price > hi and fast > slow:
            return "long"
        if price < lo and fast < slow:
            return "short"
        return None
