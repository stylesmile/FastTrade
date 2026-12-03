"""黄金期货策略 004：MACD 动量 + ATR 波动仓位（事件模式，仅做多）。

用于 COMEX 黄金主连日线。MACD 柱由负转正开多、由正转负平多；
仓位按 ATR 折算（高波动减仓）。黄金 7 年长牛，逆势做空会严重拖累，
故只做多。引擎级固定止损 + 移动止损 + 回撤熔断兜底。
"""

from quant_api import Strategy


class GoldMacdAtrStrategy(Strategy):
    """MACD 动量做多，ATR 控制仓位，动能转负离场。"""

    name = "黄金004-MACD动量"
    timeframe = "1d"
    startup_candle_count = 60
    stoploss = 0.05
    trailing_stop = 0.04
    max_drawdown = 0.18
    allow_position_add = False

    risk_per_trade = 0.01
    atr_multiplier = 2.0
    max_ratio = 0.9
    param_space = {
        "risk_per_trade": [0.005, 0.01, 0.02],
        "atr_multiplier": [1.5, 2.0, 3.0],
        "max_ratio": [0.6, 0.9],
    }

    def _ratio(self, price: float, atr: float) -> float:
        """按风险预算 / ATR 波幅计算仓位比例，高波动自动减仓。"""
        if price <= 0 or atr <= 0:
            return 0.0
        raw = (price * self.risk_per_trade) / (atr * self.atr_multiplier)
        return max(0.0, min(float(self.max_ratio), raw))

    def on_bar(self, api, candles, index):
        """MACD 柱由负转正开多、由正转负平多，ATR 定仓位。黄金长期上行，不做空。"""
        dif, dea, hist = api.macd(12, 26, 9)
        atr_series = api.atr(14)
        if index < 1:
            return
        h_now, h_prev = hist[index], hist[index - 1]
        atr = atr_series[index]
        if h_now is None or h_prev is None or atr is None:
            return
        ratio = self._ratio(api.bar_close, atr)
        if ratio <= 0:
            return
        if h_prev <= 0 < h_now and api.long_qty <= 0:
            api.buy(ratio=ratio, reason="gold_macd_long")
        elif h_prev >= 0 > h_now and api.long_qty > 0:
            api.sell(reason="gold_macd_exit")
