"""041 DOGE 1h 差异化策略（多因子打分 + EMA 体制 + 吊灯止损）。

5 年回测与每月收益见文档 24；找策略方法见文档 18。10 倍杠杆。
"""
from _diff_base import DiffBase


class DogeDiffStrategy(DiffBase):
    """041-DOGE吊灯。"""

    name = "web3_009-DOGE吊灯"
    startup_candle_count = 210
    exposure = 0.2   # 5 年寻优
    target_profit = 0.1
    chandelier_mult = 3.0
    score_buy = 0.4

    def _entry_signal(self, index, price):
        score = self._factor_score(index, price)
        e50 = self._at(self._ind["ema50"], index)
        e200 = self._at(self._ind["ema200"], index)
        if not e50 or not e200:
            return None
        if score > self.score_buy and e50 > e200:
            return "long"
        if score < -self.score_buy and e50 < e200:
            return "short"
        return None
