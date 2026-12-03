"""1h 进阶策略公共基类（供 021/022/023 复用）。

关键约定（来自前几轮真实行情教训）：
1. 用 amount= 而非 ratio= 下单，10 倍杠杆下杠杆与敞口解耦；
2. 关闭引擎移动止损，用策略内目标止盈 + 盈利回吐保护 + 趋势反转离场；
3. 指标一次性预计算并缓存，因果无未来函数；
4. 反手先平后开；
5. 提供统一持仓管理，子类只需实现 _entry_signal() 与可选的 _exit_by_signal()。
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

_DIR = str(Path(__file__).resolve().parent)
if _DIR not in sys.path:
    sys.path.insert(0, _DIR)

from _advanced_indicators import adx, rolling_vwap, supertrend  # noqa: E402

from app.modules.quant.strategy.api import Candle, Strategy  # noqa: E402
from app.modules.quant.strategy.indicators import atr, bollinger, ema, macd, rsi  # noqa: E402


class H1StrategyBase(Strategy):
    """1h 事件驱动策略基类。"""

    timeframe = "1h"
    leverage = 10
    stoploss = 0.04
    trailing_stop = 0.0
    max_drawdown = 0.60
    allow_position_add = False

    exposure = 0.5
    target_profit = 0.08
    stop_profit_ratio = 0.5
    time_stop_bars = 300
    min_hold_bars = 2

    def __init__(self) -> None:
        self._ready = False
        self._candles: list[Candle] = []
        self._ind: dict[str, list] = {}
        self._entry_bar = {"long": -1, "short": -1}
        self._peak = {"long": 0.0, "short": 0.0}

    # ---- 指标预计算 ----
    def _ensure(self, candles: list[Candle]) -> None:
        """首次回调计算全部因果指标并缓存。"""
        if self._ready:
            return
        self._candles = candles
        closes = [c.close for c in candles]
        highs = [c.high for c in candles]
        lows = [c.low for c in candles]
        self._ind["ema_fast"] = ema(closes, int(self.ema_fast))
        self._ind["ema_slow"] = ema(closes, int(self.ema_slow))
        self._ind["rsi"] = rsi(closes, 14)
        self._ind["atr"] = atr(highs, lows, closes, 14)
        dif, dea, hist = macd(closes, 12, 26, 9)
        self._ind["dif"], self._ind["dea"], self._ind["hist"] = dif, dea, hist
        mid, upper, lower = bollinger(closes, 20, 2.0)
        self._ind["bb_mid"], self._ind["bb_upper"], self._ind["bb_lower"] = mid, upper, lower
        adx_v, pdi, mdi = adx(highs, lows, closes, 14)
        self._ind["adx"], self._ind["pdi"], self._ind["mdi"] = adx_v, pdi, mdi
        st_line, st_dir = supertrend(highs, lows, closes, 10, 3.0)
        self._ind["st_line"], self._ind["st_dir"] = st_line, st_dir
        self._ind["vwap"] = rolling_vwap(candles, 20)
        self._ready = True

    @staticmethod
    def _at(s: list, i: int, default: float = 0.0) -> float:
        if 0 <= i < len(s) and s[i] is not None:
            return float(s[i])
        return default

    def _prev(self, s: list, i: int, default: float = 0.0) -> float:
        return self._at(s, i - 1, default) if i >= 1 else default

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

    def _manage(self, api: Any, index: int, price: float) -> None:
        """统一持仓管理。"""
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
            up = self._exit_by_signal(index, is_long)
            if up and held >= int(self.min_hold_bars):
                reason = reason or "signal_exit"
            if reason:
                self._close(api, side, reason)

    def _exit_by_signal(self, index: int, is_long: bool) -> bool:
        """子类可覆盖：趋势/信号反转离场。默认 EMA 反转。"""
        fast, slow = self._at(self._ind["ema_fast"], index), self._at(self._ind["ema_slow"], index)
        return (fast < slow) if is_long else (fast > slow)

    def on_bar(self, api: Any, candles: list[Candle], index: int) -> None:
        self._ensure(candles)
        if index < int(self.startup_candle_count):
            return
        price = api.bar_close
        if price <= 0:
            return
        self._manage(api, index, price)
        if api.long_qty > 1e-9 or api.short_qty > 1e-9:
            return
        signal = self._entry_signal(index, price)
        if not signal:
            return
        amount = self._amount(api, price)
        if amount <= 0:
            return
        if signal == "long":
            if api.buy(amount=amount, reason="h1_long"):
                self._entry_bar["long"] = index
                self._peak["long"] = 0.0
        elif signal == "short":
            if api.sellshort(amount=amount, reason="h1_short"):
                self._entry_bar["short"] = index
                self._peak["short"] = 0.0

    def _entry_signal(self, index: int, price: float) -> str | None:
        return None
