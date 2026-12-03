"""013 EMA-RSI 动量共振策略（1h 合约，10 倍杠杆）。

参考 Freqtrade SampleStrategy + QuantConnect 多指标共振：
- EMA 快慢线定趋势方向，RSI 定入场时机；
- 多头共振（快线在慢线上方 + RSI 偏强）开多，空头共振开空；
- 目标止盈 / 盈利回吐保护 / 趋势反转离场（见 _momentum_common）。
"""
from _momentum_common import MomentumBase


class EmaRsiMomentumStrategy(MomentumBase):
    """EMA 趋势 + RSI 动量共振，双向。"""

    name = "013-EMA-RSI动量共振"
    startup_candle_count = 160

    ema_fast = 20
    ema_slow = 150       # 寻优：长周期过滤，降低交易频率
    rsi_period = 14
    rsi_long = 62        # 寻优：只在强动量时入场
    rsi_short = 38

    stoploss = 0.04
    target_profit = 0.06
    exposure = 0.30

    param_space = {
        "ema_fast": [10, 20, 30],
        "ema_slow": [40, 60, 80],
        "rsi_long": [48, 52, 56],
        "rsi_short": [44, 48, 52],
        "target_profit": [0.04, 0.06, 0.10],
        "exposure": [0.2, 0.3, 0.4],
    }

    def _entry_signal(self, index: int, price: float) -> str | None:
        fast = self._at(self._ind["ema_fast"], index)
        slow = self._at(self._ind["ema_slow"], index)
        rsi_val = self._at(self._ind["rsi"], index, 50.0)
        if fast > slow and rsi_val > float(self.rsi_long):
            return "long"
        if fast < slow and rsi_val < float(self.rsi_short):
            return "short"
        return None
