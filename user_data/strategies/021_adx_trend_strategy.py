"""021 ADX 趋势强度过滤策略（1h，10 倍杠杆）。

参考 Freqtrade Guards/Triggers 划分 + QuantConnect ADX 指标：
- 用 ADX>阈值 作为趋势强度 Guard（过滤震荡）；
- +DI/-DI 定方向，EMA 快慢确认；
- 触发在回踩/反弹时入场，目标止盈 + 盈利回吐保护离场。
之前 1h 策略缺少趋势强度过滤，本策略专门补上这一维度。
"""
from _h1_common import H1StrategyBase


class AdxTrendStrategy(H1StrategyBase):
    """ADX 强度 + DI 方向 + EMA 确认，双向。"""

    name = "021-ADX趋势强度"
    startup_candle_count = 60
    ema_fast = 20
    ema_slow = 60

    # 5 年数据寻优：ADX 门槛提高到 35 才能过滤掉 1h 的假趋势
    adx_min = 35
    adx_exit = 25
    min_hold_bars = 5  # 最少持仓 5 根，避免频繁翻转
    target_profit = 0.08
    exposure = 0.3

    param_space = {
        "adx_min": [25, 30, 35],
        "adx_exit": [15, 20, 25],
        "target_profit": [0.05, 0.08, 0.12],
        "exposure": [0.3, 0.5, 0.8],
    }

    def _entry_signal(self, index: int, price: float) -> str | None:
        adx_val = self._at(self._ind["adx"], index)
        pdi = self._at(self._ind["pdi"], index)
        mdi = self._at(self._ind["mdi"], index)
        fast = self._at(self._ind["ema_fast"], index)
        slow = self._at(self._ind["ema_slow"], index)
        if adx_val < float(self.adx_min) or not fast or not slow:
            return None
        if pdi > mdi and fast > slow:
            return "long"
        if mdi > pdi and fast < slow:
            return "short"
        return None

    def _exit_by_signal(self, index: int, is_long: bool) -> bool:
        adx_val = self._at(self._ind["adx"], index)
        pdi = self._at(self._ind["pdi"], index)
        mdi = self._at(self._ind["mdi"], index)
        if adx_val < float(self.adx_exit):
            return True
        return (mdi > pdi) if is_long else (pdi > mdi)
