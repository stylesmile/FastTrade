"""差异化策略公共基类（033-041 复用）。

与前几轮 EMA/RSI/网格/ADX/Supertrend/VWAP 逻辑不同，本基类提供三种新机制：
1. 吊灯止损（Chandelier Exit）：以持仓期最高价 - k×ATR 作为动态止损，随盈利上移；
2. 多因子打分：趋势 + 动量 + 波动率倒数 + 拥挤度代理合成为连续分数，避免单指标频繁交叉；
3. BB squeeze 突破：布林带压缩到历史低分位后，放量突破才入场。

成交口径：amount= 仓位（与杠杆解耦）、下一根开盘成交、因果无未来函数。
"""
from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

_DIR = str(Path(__file__).resolve().parent)
if _DIR not in sys.path:
    sys.path.insert(0, _DIR)

from app.modules.quant.strategy.api import Candle, Strategy  # noqa: E402
from app.modules.quant.strategy.indicators import atr, bollinger, ema, macd, rsi, stddev  # noqa: E402


class DiffBase(Strategy):
    """差异化策略基类：吊灯止损 + 多因子 + squeeze 工具。"""

    timeframe = "1h"
    leverage = 10
    stoploss = 0.06          # 硬上限（引擎兜底）
    trailing_stop = 0.0      # 关闭引擎移动止损，用策略内吊灯止损
    max_drawdown = 0.60
    allow_position_add = False

    exposure = 0.3
    target_profit = 0.06
    chandelier_mult = 3.0    # 吊灯止损 ATR 倍数
    time_stop_bars = 300
    min_hold_bars = 2

    def __init__(self) -> None:
        self._ready = False
        self._ind: dict[str, list] = {}
        self._candles: list[Candle] = []
        self._entry_bar = {"long": -1, "short": -1}
        self._extreme = {"long": 0.0, "short": 0.0}  # 持仓期最高/最低价

    def _ensure(self, candles: list[Candle]) -> None:
        if self._ready:
            return
        self._candles = candles
        closes = [c.close for c in candles]
        highs = [c.high for c in candles]
        lows = [c.low for c in candles]
        self._ind["ema20"] = ema(closes, 20)
        self._ind["ema50"] = ema(closes, 50)
        self._ind["ema200"] = ema(closes, 200)
        self._ind["rsi"] = rsi(closes, 14)
        self._ind["atr"] = atr(highs, lows, closes, 14)
        self._ind["std"] = stddev(closes, 20)
        dif, dea, hist = macd(closes, 12, 26, 9)
        self._ind["dif"], self._ind["dea"], self._ind["hist"] = dif, dea, hist
        mid, upper, lower = bollinger(closes, 20, 2.0)
        self._ind["bb_mid"], self._ind["bb_upper"], self._ind["bb_lower"] = mid, upper, lower
        # BB 带宽序列（用于 squeeze 分位）
        width = [0.0] * len(closes)
        for i in range(len(closes)):
            if mid[i] and upper[i] and lower[i] and mid[i] > 0:
                width[i] = (upper[i] - lower[i]) / mid[i]
        self._ind["bb_width"] = width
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
        self._extreme[side] = 0.0

    def _chandelier_stop(self, index: int, is_long: bool, price: float) -> float:
        """吊灯止损价：多头 = 持仓最高价 - k×ATR，空头 = 持仓最低价 + k×ATR。"""
        a = self._at(self._ind["atr"], index)
        k = float(self.chandelier_mult)
        if is_long:
            self._extreme["long"] = max(self._extreme["long"], price)
            return self._extreme["long"] - k * a if a > 0 else 0.0
        self._extreme["short"] = min(self._extreme["short"], price) if self._extreme["short"] > 0 else price
        return self._extreme["short"] + k * a if a > 0 else 0.0

    def _manage(self, api: Any, index: int, price: float) -> None:
        """持仓管理：吊灯止损 / 目标利润 / 时间止损 / 子类信号离场。"""
        for side, attr, is_long in (("long", "long_qty", True), ("short", "short_qty", False)):
            if getattr(api, attr) <= 1e-9:
                continue
            if self._entry_bar[side] < 0:  # 首次见到持仓，初始化极值
                self._extreme[side] = price
                self._entry_bar[side] = index
            pnl = self._pnl(api, price, is_long)
            held = index - self._entry_bar[side]
            reason = None
            stop = self._chandelier_stop(index, is_long, price)
            if stop > 0 and ((price <= stop) if is_long else (price >= stop)):
                reason = "chandelier_stop"
            elif pnl >= float(self.target_profit):
                reason = "target_profit"
            elif held > int(self.time_stop_bars):
                reason = "time_stop"
            elif self._exit_signal(index, is_long) and held >= int(self.min_hold_bars):
                reason = "signal_exit"
            if reason:
                self._close(api, side, reason)

    def _exit_signal(self, index: int, is_long: bool) -> bool:
        """子类可覆盖的信号离场。"""
        return False

    def _squeeze(self, index: int, lookback: int = 60, quantile: float = 0.2) -> bool:
        """BB 带宽是否处于过去 lookback 根的低分位（波动率压缩）。"""
        if index < lookback:
            return False
        widths = self._ind["bb_width"][index - lookback:index]
        cur = self._ind["bb_width"][index]
        if cur <= 0 or not widths:
            return False
        rank = sum(1 for w in widths if w <= cur) / len(widths)
        return rank <= quantile

    def _factor_score(self, index: int, price: float) -> float:
        """多因子打分：趋势 + 动量 + 波动率倒数 + 拥挤度代理。"""
        e50 = self._at(self._ind["ema50"], index)
        e200 = self._at(self._ind["ema200"], index)
        a = self._at(self._ind["atr"], index)
        if not e50 or not e200 or a <= 0 or price <= 0:
            return 0.0
        slope = (e50 - self._at(self._ind["ema50"], index - 10, e50)) / a  # 趋势
        ret24 = (price - self._at([c.close for c in self._candles], index - 24, price)) / price
        mom = ret24 / (a / price)  # 动量
        crowding = (price - e50) / a  # 拥挤度代理（价格相对均线偏离）
        return 0.4 * slope + 0.35 * mom - 0.15 * crowding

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
            if api.buy(amount=amount, reason="diff_long"):
                self._entry_bar["long"] = index
                self._extreme["long"] = price
        elif signal == "short":
            if api.sellshort(amount=amount, reason="diff_short"):
                self._entry_bar["short"] = index
                self._extreme["short"] = price

    def _entry_signal(self, index: int, price: float) -> str | None:
        return None
