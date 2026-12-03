"""A股策略 016：KDJ 金叉 + 均线过滤（事件模式，T+1 禁空）。"""

from quant_api import Strategy


class AShareKdjMaFilterStrategy(Strategy):
    """K 上穿 D 且收盘在 60 日线上方开多，K 下穿 D 平多。"""

    name = "A-share-016 KDJ均线过滤"
    timeframe = "1d"
    startup_candle_count = 60
    allow_short = False
    stoploss = 0.07

    def on_bar(self, api, candles, index):
        if index < self.startup_candle_count:
            return
        k, d, _ = api.kdj()
        k0, k1, d0, d1 = k[index - 1], k[index], d[index - 1], d[index]
        ma60 = api.sma(60)[index]
        if None in (k0, k1, d0, d1, ma60):
            return
        close = candles[index].close
        if k0 <= d0 and k1 > d1 and close > ma60 and api.long_qty <= 0:
            api.buy(ratio=0.9, reason="ashare_kdj_ma_entry")
        elif k0 >= d0 and k1 < d1 and api.long_qty > 0:
            api.sell(reason="ashare_kdj_ma_exit")
