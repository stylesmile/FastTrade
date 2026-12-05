"""5 分钟专用策略基类：只做多的趋势翻转 + 成本闸门。

实证依据（docs/quant/31，5m 数据上的对照实验）：
- 纯均值回归在 5m 全部重亏：XAU -15.4%、ETH -47.4%、BTC -34.0%（夏普 -1.3~-3.0）；
- 纯趋势（EMA 交叉翻转）在 5m 有效：XAU +9.0%（夏普 1.02、回撤 6.6%）、
  BTC +11.4%（夏普 0.26）、ETH 仅 +1.7%；
- 做空显著拖累：XAU 关做空夏普从 0.92→1.02、BTC 从 0.06→0.26，
  ETH 关做空从 -22.5%→+1.7%。故本基类默认只做多。

为什么不能把 1h 自适应策略直接降到 5m（docs/quant/30 实测）：
1. 指标语义错位：EMA200 在 5m 上只覆盖约 16 小时；
2. 成本放大：信号频率是 1h 的 12 倍；
3. ATR 过小：吊灯止损被噪声反复扫损。

本基类的对策：
- 周期按「小时」声明、运行时乘以 bars_per_hour，保证 5m 与 1h 语义一致；
- 只做多：下降趋势时空仓等待，不做空；
- 成本闸门：开仓间隔 + 最小持仓，压制换手；
- 无硬止损、无吊灯：由快慢 EMA 交叉翻转离场（探针验证这比 ATR 止损更优，
  XAU 加 ATR 止损后收益从 +9.0% 降到 +3.7%）。
"""
from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

_DIR = str(Path(__file__).resolve().parent)
if _DIR not in sys.path:
    sys.path.insert(0, _DIR)

from app.modules.quant.strategy.api import Candle, Strategy  # noqa: E402
from app.modules.quant.strategy.indicators import ema  # noqa: E402


class Intraday5mBase(Strategy):
    """5m 只做多趋势翻转基类。"""

    timeframe = "5m"
    leverage = 10
    trailing_stop = 0.0
    allow_position_add = False
    stoploss = 0.99          # 不设硬止损，由 EMA 交叉翻转离场
    max_drawdown = 0.35

    # ---- 周期换算：参数按「小时」声明，运行时乘以 bars_per_hour ----
    trend_timeframe = "1h"
    bars_per_hour = 12          # 1 小时 = 12 根 5m
    ema_fast_h = 24             # 快速均线 24 小时（=288 根 5m）
    ema_slow_h = 72             # 慢速均线 72 小时（=864 根 5m）

    # ---- 成本闸门 ----
    min_edge_mult = 4.0         # 预留：目标空间 >= N 倍往返成本
    min_bars_between_trades = 12  # 两次开仓至少间隔 1 小时
    min_hold_bars = 12          # 最短持仓 1 小时

    exposure = 0.25
    allow_short = False         # 5m 做空实测为净拖累，默认只做多
    startup_candle_count = 0

    def __init__(self) -> None:
        self._ready = False
        self._candles: list[Candle] = []
        self._ind: dict[str, list] = {}
        self._last_entry_bar = -10**9
        self._entry_bar = -1

    def _ensure(self, candles: list[Candle]) -> None:
        if self._ready:
            return
        self._candles = candles
        bph = int(self.bars_per_hour)
        closes = [c.close for c in candles]
        self._ind["ema_fast"] = ema(closes, int(self.ema_fast_h) * bph)
        self._ind["ema_slow"] = ema(closes, int(self.ema_slow_h) * bph)
        self.startup_candle_count = int(self.ema_slow_h) * bph + bph
        self._ready = True

    @staticmethod
    def _at(s: list, i: int, default: float = 0.0) -> float:
        if 0 <= i < len(s) and s[i] is not None:
            return float(s[i])
        return default

    def long_trend(self, index: int) -> int:
        """趋势方向：快慢 EMA 排列。+1 上升 / -1 下降。"""
        fast = self._at(self._ind["ema_fast"], index)
        slow = self._at(self._ind["ema_slow"], index)
        if fast <= 0 or slow <= 0:
            return 0
        return 1 if fast > slow else (-1 if fast < slow else 0)

    def _round_trip_cost(self, api: Any) -> float:
        """往返成本（手续费 + 滑点）。"""
        return 2.0 * (float(getattr(api, "fee_rate", 0.0)) + float(getattr(api, "slippage", 0.0)))

    def _edge_ok(self, api: Any, target_move: float) -> bool:
        """目标空间是否足够覆盖 N 倍往返成本。"""
        cost = self._round_trip_cost(api)
        if cost <= 0:
            return True
        return target_move >= float(self.min_edge_mult) * cost

    def _amount(self, api: Any, price: float) -> float:
        if price <= 0:
            return 0.0
        return max(0.0, float(api.equity)) * float(self.exposure) / price

    def on_bar(self, api: Any, candles: list[Candle], index: int) -> None:
        self._ensure(candles)
        if index < int(self.startup_candle_count):
            return
        price = api.bar_close
        if price <= 0:
            return

        trend = self.long_trend(index)
        held = index - self._entry_bar

        # 离场：趋势翻转（仅在满足最短持仓后，避免刚开仓即被翻出）
        if api.long_qty > 1e-9:
            if trend <= 0 and held >= int(self.min_hold_bars):
                api.sell(reason="trend_flip")
                self._entry_bar = -1
            return
        if api.short_qty > 1e-9:
            if trend >= 0 and held >= int(self.min_hold_bars):
                api.buycover(reason="trend_flip")
                self._entry_bar = -1
            return

        if trend == 0:
            return
        if trend < 0 and not bool(self.allow_short):
            return  # 只做多：下降趋势空仓等待
        if index - self._last_entry_bar < int(self.min_bars_between_trades):
            return
        # 成本闸门：以「快慢均线间距」作为预期空间的代理
        fast = self._at(self._ind["ema_fast"], index)
        slow = self._at(self._ind["ema_slow"], index)
        if slow > 0 and not self._edge_ok(api, abs(fast - slow) / slow * 3.0):
            return

        amount = self._amount(api, price)
        if amount <= 0:
            return
        if trend > 0 and api.buy(amount=amount, reason="trend_long"):
            self._entry_bar = index
            self._last_entry_bar = index
        elif trend < 0 and bool(self.allow_short) and api.sellshort(amount=amount, reason="trend_short"):
            self._entry_bar = index
            self._last_entry_bar = index
