"""A股策略 034：RSI 均值回归（事件模式，T+1 做多，不做空）。"""

from quant_api import Strategy


class AShareRsiReversionStrategy(Strategy):
    """RSI 超卖买入、回归中枢平多；A股仅做多。"""

    name = "A-share-034 RSI均值回归"
    timeframe = "1d"
    startup_candle_count = 14
    allow_short = False  # A股禁止做空 | Long only
    stoploss = 0.06
    trailing_stop = 0.05  # 移动止损锁定回归利润 | Trail profits

    def on_bar(self, api, candles, index):
        """RSI 低位开多、回到中位平多。"""
        if index < self.startup_candle_count:
            return
        rsi = api.rsi(14)
        prev, now = rsi[index - 1], rsi[index]
        if prev is None or now is None:
            return
        if prev < 30 and now >= 30 and api.long_qty <= 0:
            # RSI 从超卖区回升，买入 | Recovery from oversold
            api.buy(ratio=0.9, reason="ashare_rsi_oversold")
            api.log(f"A股 RSI 超卖回升({now:.1f})，开多")
        elif now >= 55 and api.long_qty > 0:
            # 回归中枢，平多 | Reverted to midline
            api.sell(reason="ashare_rsi_revert")
            api.log(f"A股 RSI 回归中枢({now:.1f})，平多")
