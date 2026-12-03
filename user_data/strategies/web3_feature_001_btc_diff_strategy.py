"""033 BTC 1h 差异化策略（多因子打分（趋势+动量+拥挤度代理）+ 吊灯止损）。

5 年回测与每月收益见文档 24；找策略方法见文档 18。10 倍杠杆。
"""
from _diff_base import DiffBase


class BtcDiffStrategy(DiffBase):
    """033-BTC多因子。"""

    name = "web3_001-BTC多因子"
    startup_candle_count = 210
    exposure = 0.2   # 5 年寻优
    target_profit = 0.1
    score_buy = 0.6      # 做多分数阈值
    score_sell = -0.6    # 做空分数阈值

    def _entry_signal(self, index, price):
        score = self._factor_score(index, price)
        if score > self.score_buy:
            return "long"
        if score < self.score_sell:
            return "short"
        return None
