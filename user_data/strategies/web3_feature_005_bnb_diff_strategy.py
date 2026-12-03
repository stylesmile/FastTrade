"""037 BNB 1h 差异化策略（BB squeeze 压缩后放量突破 + 吊灯止损）。

5 年回测与每月收益见文档 24；找策略方法见文档 18。10 倍杠杆。
"""
from _diff_base import DiffBase


class BnbDiffStrategy(DiffBase):
    """037-BNB挤压突破。"""

    name = "web3_005-BNB挤压突破"
    startup_candle_count = 210
    exposure = 0.2   # 5 年寻优
    target_profit = 0.04
    vol_mult = 1.5        # 放量确认倍数
    score_buy = 0.3

    def _entry_signal(self, index, price):
        if not self._squeeze(index):
            return None
        upper = self._at(self._ind["bb_upper"], index)
        lower = self._at(self._ind["bb_lower"], index)
        mid = self._at(self._ind["bb_mid"], index)
        if not upper or not lower or not mid:
            return None
        avg_vol = sum(c.volume for c in self._candles[index-20:index]) / 20 if index >= 20 else 0
        vol_ratio = self._candles[index].volume / avg_vol if avg_vol > 0 else 0
        if vol_ratio < self.vol_mult:
            return None
        if price > upper:
            return "long"
        if price < lower:
            return "short"
        return None
