"""示例策略：布林带均值回归（事件模式，标准自行计算）。"""

from quant_api import Strategy


class BollingerReversionStrategy(Strategy):
    """20 日均线 ± 2 倍标准差的均值回归。

    价格触及下轨视为短期超卖，开多；回到中轨附近说明均值回归完成，平多。
    标准差用当前及之前窗口内的收盘价自行计算（引擎未提供 std 指标），
    切片到 index+1 保证不使用未来 K 线。
    """

    name = "布林带均值回归"
    timeframe = "1h"
    startup_candle_count = 20

    PERIOD = 20  # 均线与标准差窗口
    DEVIATION = 2.0  # 轨道宽度：标准差倍数

    def on_bar(self, api, candles, index):
        """触及下轨开多、回归中轨平多。"""
        if index < self.PERIOD - 1:
            return
        closes = [candle.close for candle in candles[: index + 1]]
        window = closes[-self.PERIOD :]
        mid = sum(window) / self.PERIOD
        variance = sum((value - mid) ** 2 for value in window) / self.PERIOD
        std = variance**0.5
        lower = mid - self.DEVIATION * std
        price = api.bar_close
        if price <= lower:
            api.buy(ratio=0.9, reason="bb_lower_band")
            api.log(f"价格 {price:.2f} 触及下轨 {lower:.2f}，开多")
        elif price >= mid and api.long_qty > 0:
            api.sell(reason="bb_back_to_mid")
            api.log(f"价格 {price:.2f} 回归中轨 {mid:.2f}，平多")
