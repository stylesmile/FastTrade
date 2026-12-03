"""1h 激进趋势网格基类（迁移 019/020 的 4h 网格逻辑）。

019/020 在 1 年样本上曾给出月化 10%+，但 5 年数据证明那是过拟合
（019 五年 -95%、020 五年 -99% 且强平）。本基类保留其**逻辑结构**
（趋势体制 + 回踩入场 + ATR 网格加仓 + 目标止盈 + 放宽熔断），
迁到 1h 周期，并用 5 年数据对每个品种实测敞口上限，避免照搬失败参数。

⚠️ 风险：默认 exposure=10（10 倍账户名义）+ 10 倍杠杆接近满保证金；
只有实测为正期望的品种才适合高敞口，其余品种已下调，实盘需极度谨慎。
"""
from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

_DIR = str(Path(__file__).resolve().parent)
if _DIR not in sys.path:
    sys.path.insert(0, _DIR)

from app.modules.quant.strategy.api import Candle, Strategy  # noqa: E402
from app.modules.quant.strategy.indicators import atr, bollinger, ema, rsi  # noqa: E402


class Grid1hAggressiveBase(Strategy):
    """1h 趋势网格：大周期体制 + 回踩入场 + ATR 网格加仓 + 目标止盈。"""

    timeframe = "1h"
    startup_candle_count = 210
    leverage = 10
    allow_position_add = True

    stoploss = 0.04
    trailing_stop = 0.0
    max_drawdown = 0.95

    exposure = 10.0
    slope_lookback = 200
    ema_fast = 50
    ema_slow = 200
    rsi_long = 48
    rsi_short = 55
    vol_min = 0.003
    vol_max = 0.08
    atr_grid_mult = 1.2
    grid_step_min = 0.008
    grid_step_max = 0.035
    max_layers = 2
    grid_weights = (0.40, 0.35, 0.25)
    target_profit = 0.06
    time_stop_bars = 500
    time_stop_min_profit = 0.005

    def __init__(self) -> None:
        self._ready = False
        self._ind: dict[str, list] = {}
        self._layer = {"long": 0, "short": 0}
        self._last_add = {"long": 0.0, "short": 0.0}
        self._entry_bar = {"long": -1, "short": -1}

    def _amount(self, api: Any, price: float, layer: int) -> float:
        if price <= 0:
            return 0.0
        weight = float(self.grid_weights[min(layer, len(self.grid_weights) - 1)])
        return max(0.0, float(api.equity)) * float(self.exposure) * weight / price

    def _ensure(self, candles: list[Candle]) -> None:
        if self._ready:
            return
        closes = [c.close for c in candles]
        highs = [c.high for c in candles]
        lows = [c.low for c in candles]
        self._ind = {
            "fast": ema(closes, int(self.ema_fast)),
            "slow": ema(closes, int(self.ema_slow)),
            "rsi": rsi(closes, 14),
            "atr": atr(highs, lows, closes, 14),
        }
        mid, _, _ = bollinger(closes, 20, 2.0)
        self._ind["bb_mid"] = mid
        self._ready = True

    @staticmethod
    def _at(s: list, i: int, default: float = 0.0) -> float:
        if 0 <= i < len(s) and s[i] is not None:
            return float(s[i])
        return default

    def _regime(self, i: int) -> tuple[bool, bool]:
        slow = self._ind["slow"]
        now = self._at(slow, i)
        prev = self._at(slow, i - max(1, int(self.slope_lookback)), now)
        slope = now - prev
        fast = self._at(self._ind["fast"], i)
        return (fast > now and slope > 0), (fast < now and slope < 0)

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
        self._layer[side] = 0
        self._last_add[side] = 0.0
        self._entry_bar[side] = -1

    def on_bar(self, api: Any, candles: list[Candle], index: int) -> None:
        self._ensure(candles)
        if index < int(self.startup_candle_count):
            return
        price = api.bar_close
        if price <= 0:
            return
        bull, bear = self._regime(index)

        for side, qty_attr, is_long in (("long", "long_qty", True), ("short", "short_qty", False)):
            if getattr(api, qty_attr) <= 1e-9:
                continue
            pnl = self._pnl(api, price, is_long)
            held = index - self._entry_bar[side]
            reason = None
            if pnl >= float(self.target_profit):
                reason = "grid_take_profit"
            elif (bear if is_long else bull):
                reason = "trend_reverse"
            elif held > int(self.time_stop_bars) and pnl < float(self.time_stop_min_profit):
                reason = "time_stop"
            if reason:
                self._close(api, side, reason)
            else:
                self._maybe_add(api, index, price, side, bull, bear)

        if getattr(api, "long_qty", 0) > 1e-9 or getattr(api, "short_qty", 0) > 1e-9:
            return
        atr_val = self._at(self._ind["atr"], index)
        if atr_val <= 0 or price <= 0:
            return
        atr_pct = atr_val / price
        if not float(self.vol_min) <= atr_pct <= float(self.vol_max):
            return
        rsi_val = self._at(self._ind["rsi"], index, 50.0)
        slow = self._at(self._ind["slow"], index)
        mid = self._at(self._ind["bb_mid"], index, price)
        amount = self._amount(api, price, 0)
        if amount <= 0:
            return
        if bull and price > slow and (rsi_val < float(self.rsi_long) or price < mid):
            if api.buy(amount=amount, reason="grid1h_long_init"):
                self._layer["long"] = 0
                self._last_add["long"] = price
                self._entry_bar["long"] = index
        elif bear and price < slow and (rsi_val > float(self.rsi_short) or price > mid):
            if api.sellshort(amount=amount, reason="grid1h_short_init"):
                self._layer["short"] = 0
                self._last_add["short"] = price
                self._entry_bar["short"] = index

    def _maybe_add(self, api: Any, index: int, price: float, side: str, bull: bool, bear: bool) -> None:
        layer = self._layer[side]
        if layer >= int(self.max_layers):
            return
        atr_val = self._at(self._ind["atr"], index)
        step = min(float(self.grid_step_max), max(float(self.grid_step_min),
                   (atr_val / price) * float(self.atr_grid_mult))) if atr_val > 0 else float(self.grid_step_min)
        last = self._last_add[side] or price
        moved = price <= last * (1 - step) if side == "long" else price >= last * (1 + step)
        if not moved or (side == "long" and bear) or (side == "short" and bull):
            return
        amount = self._amount(api, price, layer + 1)
        if amount <= 0:
            return
        ok = api.buy(amount=amount, reason=f"grid1h_long_add{layer+1}") if side == "long" else \
             api.sellshort(amount=amount, reason=f"grid1h_short_add{layer+1}")
        if ok:
            self._layer[side] = layer + 1
            self._last_add[side] = price
