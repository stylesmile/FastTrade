"""023 VWAP 均值回归策略（1h，10 倍杠杆）。

参考 VWAP 锚定 + 布林带 + RSI（Freqtrade SampleStrategy 的均值回归变体）：
- 价格显著偏离滚动 VWAP（如低于下轨）且 RSI 超卖 → 做多回归；
- 高于上轨且 RSI 超买 → 做空回归；
- 回到 VWAP 附近即止盈，配合趋势过滤避免在强趋势中逆势接刀。
与前几轮纯趋势策略互补，是震荡市的补位策略。
"""
from _h1_common import H1StrategyBase


class VwapReversionStrategy(H1StrategyBase):
    """VWAP 偏离 + 布林极值 + RSI 确认的均值回归，双向。"""

    name = "023-VWAP均值回归"
    startup_candle_count = 60
    ema_fast = 20
    ema_slow = 60

    dev_pct = 0.03      # 偏离 VWAP 的最小比例（5 年寻优：提高门槛降频）
    rsi_oversold = 35
    rsi_overbought = 65
    target_profit = 0.04
    stop_profit_ratio = 0.5
    exposure = 0.4
    time_stop_bars = 120

    param_space = {
        "dev_pct": [0.01, 0.015, 0.025],
        "rsi_oversold": [30, 35, 40],
        "rsi_overbought": [60, 65, 70],
        "target_profit": [0.03, 0.04, 0.06],
        "exposure": [0.3, 0.4, 0.6],
    }

    def _entry_signal(self, index: int, price: float) -> str | None:
        vwap = self._at(self._ind["vwap"], index)
        lower = self._at(self._ind["bb_lower"], index)
        upper = self._at(self._ind["bb_upper"], index)
        rsi_val = self._at(self._ind["rsi"], index, 50.0)
        if vwap <= 0:
            return None
        dev = (price - vwap) / vwap
        if dev <= -float(self.dev_pct) and price < lower and rsi_val < float(self.rsi_oversold):
            return "long"
        if dev >= float(self.dev_pct) and price > upper and rsi_val > float(self.rsi_overbought):
            return "short"
        return None

    def _exit_by_signal(self, index: int, is_long: bool) -> bool:
        """不强制信号离场：均值回归由目标止盈/盈利保护/时间止损负责。"""
        return False
