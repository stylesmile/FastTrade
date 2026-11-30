"""黄金期货策略 104：MACD+ATR · 激进版（futures_004 的激进变体）。

⚠️ 风险警告：单笔风险预算从 1% 提到 4%、仓位上限提到 1.0（满仓）、
ATR 乘数降到 1.0（高波动也不减仓）、放宽止损至 8% 与熔断 40%。
仓位与回撤显著放大，只供研究/寻优。稳健版用 futures_004。
"""

from quant_api import Strategy


class GoldMacdAggressiveStrategy(Strategy):
    """MACD 激进版：高仓位、宽止损，ATR 几乎不减仓。"""

    name = "黄金104-MACD激进"
    timeframe = "1d"
    startup_candle_count = 40
    stoploss = 0.08
    trailing_stop = 0.06
    max_drawdown = 0.40
    allow_position_add = False

    risk_per_trade = 0.04
    atr_multiplier = 1.0
    max_ratio = 1.0
    param_space = {
        "risk_per_trade": [0.02, 0.04, 0.06],
        "atr_multiplier": [0.8, 1.0, 1.5],
        "max_ratio": [0.9, 1.0],
    }

    def _ratio(self, price: float, atr: float) -> float:
        """按风险预算 / ATR 计算仓位；ATR 乘数小 → 高波动也不稀释仓位。"""
        if price <= 0 or atr <= 0:
            return 0.0
        raw = (price * self.risk_per_trade) / (atr * self.atr_multiplier)
        return max(0.0, min(float(self.max_ratio), raw))

    def on_bar(self, api, candles, index):
        """MACD 柱由负转正满仓做多、由正转负平多；黄金长期上行，不做空。"""
        dif, dea, hist = api.macd(8, 21, 5)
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
            api.buy(ratio=ratio, reason="gold_macd_agg_long")
        elif h_prev >= 0 > h_now and api.long_qty > 0:
            api.sell(reason="gold_macd_agg_exit")
