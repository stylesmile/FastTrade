"""022 Supertrend 趋势跟踪策略（1h，10 倍杠杆）。

⚠️ 5 年回测结论：本策略在 BTC/PAXG 上为负期望（-53%/-17%），多轮参数优化（延长持仓、
调敞口/目标利润）均无法转正，仅 ETH 上 +13%。保留作为「Supertrend 单指标在 1h 上
不足以稳定盈利」的研究样本，不建议实盘；若要使用须叠加 ADX 强趋势过滤（见 021）。

参考 Supertrend（ATR 动态通道）+ 布林中轨过滤：
- Supertrend 由空翻多（方向 -1→1）且价格站上布林中轨 → 开多；
- 由多翻空（1→-1）且价格跌破中轨 → 开空；
- 方向再次翻转即离场，配合目标止盈。
与前几轮的均线/MACD 逻辑不同，Supertrend 用 ATR 自适应跟踪止盈，抗噪更强。
"""
from _h1_common import H1StrategyBase


class SupertrendStrategy(H1StrategyBase):
    """Supertrend 方向翻转 + 布林中轨过滤，双向。"""

    name = "022-Supertrend趋势"
    startup_candle_count = 60
    ema_fast = 20
    ema_slow = 60

    target_profit = 0.10
    stop_profit_ratio = 0.5
    exposure = 0.5

    param_space = {
        "target_profit": [0.06, 0.10, 0.15],
        "stop_profit_ratio": [0.4, 0.5, 0.6],
        "exposure": [0.3, 0.5, 0.8],
    }

    def _entry_signal(self, index: int, price: float) -> str | None:
        st_dir = self._at(self._ind["st_dir"], index, 0)
        st_prev = self._at(self._ind["st_dir"], index - 1, 0)
        mid = self._at(self._ind["bb_mid"], index, price)
        if st_prev < 0 <= st_dir and price > mid:
            return "long"
        if st_prev > 0 >= st_dir and price < mid:
            return "short"
        return None

    def _exit_by_signal(self, index: int, is_long: bool) -> bool:
        st_dir = self._at(self._ind["st_dir"], index, 0)
        return (st_dir < 0) if is_long else (st_dir > 0)
