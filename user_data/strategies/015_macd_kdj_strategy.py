"""015 MACD 零轴趋势策略（1h 合约，10 倍杠杆）。

调研发现 MACD/KDJ 在 1h 频繁交叉是噪音（初版 300 笔/年全负期望）。
重新设计为**低频 MACD 零轴趋势 + EMA200 体制过滤 + 目标止盈**：
- 只在 EMA 大周期体制明确时，MACD DIF 上穿零轴开多 / 下穿零轴开空；
- 目标止盈 + 盈利回吐保护 + 趋势反转离场（见 _momentum_common）。
"""
from _momentum_common import MomentumBase


class MacdKdjStrategy(MomentumBase):
    """MACD 零轴趋势 + 大周期过滤，双向低频。"""

    name = "015-MACD零轴趋势"
    startup_candle_count = 210

    ema_fast = 50
    ema_slow = 200
    rsi_period = 14

    stoploss = 0.04
    target_profit = 0.10
    stop_profit_ratio = 0.5
    exposure = 0.30
    time_stop_bars = 500

    param_space = {
        "target_profit": [0.06, 0.10, 0.15],
        "stop_profit_ratio": [0.4, 0.5, 0.6],
        "exposure": [0.2, 0.3, 0.5],
    }

    def _entry_signal(self, index: int, price: float) -> str | None:
        dif = self._at(self._ind["macd_dif"], index)
        dif_prev = self._prev(self._ind["macd_dif"], index)
        fast = self._at(self._ind["ema_fast"], index)
        slow = self._at(self._ind["ema_slow"], index)
        if not dif or not fast or not slow:
            return None
        # DIF 上穿零轴 + 多头体制
        if dif_prev <= 0 < dif and fast > slow:
            return "long"
        # DIF 下穿零轴 + 空头体制
        if dif_prev >= 0 > dif and fast < slow:
            return "short"
        return None

    def _exit_by_trend(self, index: int, is_long: bool) -> bool:
        """EMA 体制反转离场。"""
        fast, slow = self._at(self._ind["ema_fast"], index), self._at(self._ind["ema_slow"], index)
        return (fast < slow) if is_long else (fast > slow)
