"""动量类策略公共基类（供 013/014/015 三个策略复用）。

设计原则（来自前两轮真实行情优化 + 网上优秀策略调研）：
1. **仓位与杠杆解耦**：用 api.buy(amount=净值×敞口/价格)，不用 ratio=，
   避免 10 倍杠杆把比例预算放大成数倍账户名义。
2. **关闭引擎移动止损**：3% 移动止损会截断利润、让目标止盈永不触发，
   是前两轮 BTC/ETH 亏损的根因。改用策略内「渐进止盈 + 趋势反转离场」。
3. **指标因果**：一次性预计算全序列并缓存，只读取 index 及之前的数据，无未来函数。
4. **反手先平后开**：引擎支持同 bar 反手。

本文件以 _ 开头，策略加载器会跳过；具体策略通过把它加入 sys.path 后导入。
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

_STRATEGY_DIR = str(Path(__file__).resolve().parent)
if _STRATEGY_DIR not in sys.path:
    sys.path.insert(0, _STRATEGY_DIR)

from app.modules.quant.strategy.api import Candle, Strategy  # noqa: E402
from app.modules.quant.strategy.indicators import atr, bollinger, ema, kdj, macd, rsi  # noqa: E402


class MomentumBase(Strategy):
    """动量策略基类：提供指标缓存、仓位计算、持仓管理。"""

    timeframe = "1h"
    leverage = 10

    # 风控：关闭移动止损，用策略内渐进止盈
    stoploss = 0.04
    trailing_stop = 0.0
    max_drawdown = 0.50
    allow_position_add = False

    exposure = 0.30          # 单笔名义敞口（占净值）
    target_profit = 0.06     # 目标利润率
    stop_profit_ratio = 0.5  # 达到目标利润的比例后启动保护性离场
    time_stop_bars = 300     # 时间止损
    min_hold_bars = 2        # 最少持仓根数，避免同 bar 反复进出

    def __init__(self) -> None:
        self._ready = False
        self._candles: list[Candle] = []
        self._ind: dict[str, list] = {}
        self._entry_bar = {"long": -1, "short": -1}
        self._peak_pnl = {"long": 0.0, "short": 0.0}

    # ---- 指标预计算 ----
    def _ensure_indicators(self, candles: list[Candle]) -> None:
        """首次回调时计算全部指标（因果，无未来数据）。"""
        if self._ready:
            return
        self._candles = candles  # 供通道突破等策略读取历史高低点
        closes = [c.close for c in candles]
        highs = [c.high for c in candles]
        lows = [c.low for c in candles]
        self._ind = {
            "ema_fast": ema(closes, int(self.ema_fast)),
            "ema_slow": ema(closes, int(self.ema_slow)),
            "rsi": rsi(closes, int(self.rsi_period)),
            "atr": atr(highs, lows, closes, 14),
        }
        dif, dea, hist = macd(closes, 12, 26, 9)
        self._ind["macd_dif"], self._ind["macd_dea"], self._ind["macd_hist"] = dif, dea, hist
        k, d, j = kdj(highs, lows, closes, 9)
        self._ind["k"], self._ind["d"], self._ind["j"] = k, d, j
        mid, upper, lower = bollinger(closes, 20, 2.0)
        self._ind["bb_mid"], self._ind["bb_upper"], self._ind["bb_lower"] = mid, upper, lower
        self._ready = True

    @staticmethod
    def _at(series: list, index: int, default: float = 0.0) -> float:
        """安全读取序列，None/越界返回默认值。"""
        if 0 <= index < len(series) and series[index] is not None:
            return float(series[index])
        return default

    def _prev(self, series: list, index: int) -> float:
        """读取上一根值。"""
        return self._at(series, index - 1) if index >= 1 else 0.0

    # ---- 仓位 ----
    def _amount(self, api: Any, price: float) -> float:
        """按账户净值 × 敞口计算名义数量，与杠杆倍数无关。"""
        if price <= 0:
            return 0.0
        equity = max(0.0, float(api.equity))
        return equity * float(self.exposure) / price

    # ---- 持仓盈亏（对多空都已带正确符号）----
    def _pnl_pct(self, api: Any, price: float, is_long: bool) -> float:
        pos = api.position
        if is_long:
            cost = float(pos.get("long_cost", 0.0) or 0.0)
            return (price - cost) / cost if cost > 0 else 0.0
        proceeds = float(pos.get("short_proceeds", 0.0) or 0.0)
        return (proceeds - price) / proceeds if proceeds > 0 else 0.0

    def _close(self, api: Any, side: str, reason: str) -> None:
        """平仓并重置状态。"""
        if side == "long":
            api.sell(reason=reason)
        else:
            api.buycover(reason=reason)
        self._entry_bar[side] = -1
        self._peak_pnl[side] = 0.0

    def _manage_position(self, api: Any, index: int, price: float) -> None:
        """持仓管理：目标利润 / 趋势反转 / 回撤保护 / 时间止损。

        子类可覆盖以定制离场逻辑。
        """
        for side, qty_attr in (("long", "long_qty"), ("short", "short_qty")):
            if getattr(api, qty_attr) <= 1e-9:
                continue
            is_long = side == "long"
            pnl = self._pnl_pct(api, price, is_long)
            held = index - self._entry_bar[side]
            # 更新峰值盈亏
            self._peak_pnl[side] = max(self._peak_pnl[side], pnl)
            reason = None
            if pnl >= float(self.target_profit):
                reason = "target_profit"
            elif pnl > 0 and self._peak_pnl[side] > float(self.target_profit) * float(self.stop_profit_ratio) \
                    and pnl < self._peak_pnl[side] * 0.5:
                reason = "profit_protect"  # 盈利回吐一半
            elif held > int(self.time_stop_bars):
                reason = "time_stop"
            if self._exit_by_trend(index, is_long) and held >= int(self.min_hold_bars):
                reason = reason or "trend_reverse"
            if reason:
                self._close(api, side, reason)

    def _exit_by_trend(self, index: int, is_long: bool) -> bool:
        """趋势反转判定，子类可覆盖。默认用 EMA 快慢关系。"""
        fast, slow = self._at(self._ind["ema_fast"], index), self._at(self._ind["ema_slow"], index)
        return (fast < slow) if is_long else (fast > slow)

    # ---- 主回调 ----
    def on_bar(self, api: Any, candles: list[Candle], index: int) -> None:
        """逐根 K 线：先持仓管理，再找入场。"""
        self._ensure_indicators(candles)
        if index < int(self.startup_candle_count):
            return
        price = api.bar_close
        if price <= 0:
            return
        self._manage_position(api, index, price)

        if api.long_qty > 1e-9 or api.short_qty > 1e-9:
            return
        signal = self._entry_signal(index, price)  # 子类实现
        if not signal:
            return
        amount = self._amount(api, price)
        if amount <= 0:
            return
        if signal == "long":
            if api.buy(amount=amount, reason="momentum_long"):
                self._entry_bar["long"] = index
                self._peak_pnl["long"] = 0.0
        elif signal == "short":
            if api.sellshort(amount=amount, reason="momentum_short"):
                self._entry_bar["short"] = index
                self._peak_pnl["short"] = 0.0

    def _entry_signal(self, index: int, price: float) -> str | None:
        """子类实现，返回 'long'/'short'/None。"""
        return None
