"""9 品种 1h 动量策略公共基类（024-032 复用）。

迁移自 013 EMA-RSI 动量共振——这是 5 年数据上唯一被验证有正 edge 的 1h 逻辑
（PAXG 上 +12.98%、夏普 1.13，见文档 21）。核心：
- 长周期 EMA 慢线（150）过滤趋势方向，降低假信号；
- RSI 强动量门槛（62/38）才入场，避免震荡来回打脸；
- amount= 仓位与杠杆解耦；关闭移动止损，用目标止盈 + 盈利回吐保护。

每个品种一个薄策略文件，只声明品种相关参数；5 年回测结果见文档 23。
"""
from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

_DIR = str(Path(__file__).resolve().parent)
if _DIR not in sys.path:
    sys.path.insert(0, _DIR)

from app.modules.quant.strategy.api import Candle, Strategy  # noqa: E402
from app.modules.quant.strategy.indicators import atr, ema, rsi  # noqa: E402


class Momentum9Base(Strategy):
    """长趋势 EMA + RSI 强动量，双向。"""

    timeframe = "1h"
    leverage = 10
    stoploss = 0.05
    trailing_stop = 0.0
    max_drawdown = 0.60
    allow_position_add = False

    ema_fast = 20
    ema_slow = 150
    rsi_period = 14
    rsi_long = 62
    rsi_short = 38
    target_profit = 0.06
    stop_profit_ratio = 0.5
    exposure = 0.3
    time_stop_bars = 300
    min_hold_bars = 2

    def __init__(self) -> None:
        self._ready = False
        self._ind: dict[str, list] = {}
        self._entry_bar = {"long": -1, "short": -1}
        self._peak = {"long": 0.0, "short": 0.0}

    def _ensure(self, candles: list[Candle]) -> None:
        if self._ready:
            return
        closes = [c.close for c in candles]
        highs = [c.high for c in candles]
        lows = [c.low for c in candles]
        self._ind["fast"] = ema(closes, int(self.ema_fast))
        self._ind["slow"] = ema(closes, int(self.ema_slow))
        self._ind["rsi"] = rsi(closes, int(self.rsi_period))
        self._ind["atr"] = atr(highs, lows, closes, 14)
        self._ready = True

    @staticmethod
    def _at(s: list, i: int, default: float = 0.0) -> float:
        if 0 <= i < len(s) and s[i] is not None:
            return float(s[i])
        return default

    def _amount(self, api: Any, price: float) -> float:
        if price <= 0:
            return 0.0
        return max(0.0, float(api.equity)) * float(self.exposure) / price

    def _pnl(self, api: Any, price: float, is_long: bool) -> float:
        pos = api.position
        if is_long:
            cost = float(pos.get("long_cost", 0.0) or 0.0)
            return (price - cost) / cost if cost > 0 else 0.0
        proceeds = float(pos.get("short_proceeds", 0.0) or 0.0)
        return (proceeds - price) / proceeds if proceeds > 0 else 0.0

    def _close(self, api: Any, side: str, reason: str) -> None:
        if side == "long":
            api.sell(reason=reason)
        else:
            api.buycover(reason=reason)
        self._entry_bar[side] = -1
        self._peak[side] = 0.0

    def on_bar(self, api: Any, candles: list[Candle], index: int) -> None:
        self._ensure(candles)
        if index < int(self.startup_candle_count):
            return
        price = api.bar_close
        if price <= 0:
            return
        fast = self._at(self._ind["fast"], index)
        slow = self._at(self._ind["slow"], index)
        if not fast or not slow:
            return

        for side, attr, is_long in (("long", "long_qty", True), ("short", "short_qty", False)):
            if getattr(api, attr) <= 1e-9:
                continue
            pnl = self._pnl(api, price, is_long)
            held = index - self._entry_bar[side]
            self._peak[side] = max(self._peak[side], pnl)
            reason = None
            if pnl >= float(self.target_profit):
                reason = "target_profit"
            elif pnl > 0 and self._peak[side] > float(self.target_profit) * float(self.stop_profit_ratio) \
                    and pnl < self._peak[side] * 0.5:
                reason = "profit_protect"
            elif held > int(self.time_stop_bars):
                reason = "time_stop"
            elif (fast < slow) if is_long else (fast > slow):
                reason = "trend_reverse"
            if reason and held >= int(self.min_hold_bars):
                self._close(api, side, reason)

        if api.long_qty > 1e-9 or api.short_qty > 1e-9:
            return
        # 波动率过滤：ATR% 需在合理区间
        atr_val = self._at(self._ind["atr"], index)
        if atr_val <= 0 or price <= 0:
            return
        atr_pct = atr_val / price
        if not 0.002 <= atr_pct <= 0.12:
            return
        rsi_val = self._at(self._ind["rsi"], index, 50.0)
        amount = self._amount(api, price)
        if amount <= 0:
            return
        if fast > slow and rsi_val > float(self.rsi_long):
            if api.buy(amount=amount, reason="m9_long"):
                self._entry_bar["long"] = index
                self._peak["long"] = 0.0
        elif fast < slow and rsi_val < float(self.rsi_short):
            if api.sellshort(amount=amount, reason="m9_short"):
                self._entry_bar["short"] = index
                self._peak["short"] = 0.0
