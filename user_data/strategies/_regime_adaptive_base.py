"""市场状态自适应策略基类：趋势跟踪 / 均值回归按 regime 切换。

参考网上优秀方案（见 docs/quant/29）：
- Freqtrade Strategy Customization / Callbacks：信号收盘产生、下一开盘成交；动态 ATR 止损与仓位。
- arXiv 2205.11122：Hurst 状态切换能提升收益但抬高波动，须配风控。
- arXiv 2602.11708 AdaptiveTrend：ATR 吊灯止损贡献最大、参数随制度自适应。

状态判别（本基类用核心库新增的 ADX/效率系数）：
    ER = efficiency_ratio(close, n)      # 趋势效率，0..1
    ADX = adx(high, low, close)          # 趋势强度
    趋势分 score = 0.5*ER_norm + 0.5*ADX_norm
    带滞回：score>=0.60 切趋势态；<=0.40 切震荡态；中间维持原状态。

关键约定（来自历史教训）：
- amount= 仓位，与杠杆解耦；禁用 ratio=。
- 关闭引擎移动止损，策略内 ATR 吊灯止损（单调上移）。
- 宽价格止损(6~10%) + 小敞口(0.18~0.32)，把权益风险锁在 2~4%/笔。
"""
from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

_DIR = str(Path(__file__).resolve().parent)
if _DIR not in sys.path:
    sys.path.insert(0, _DIR)

from app.modules.quant.strategy.api import Candle, Strategy  # noqa: E402
from app.modules.quant.strategy.indicators import adx, atr, bollinger, efficiency_ratio, ema, rsi  # noqa: E402  # noqa: E402


class RegimeAdaptiveBase(Strategy):
    """趋势/震荡自适应基类。"""

    timeframe = "1h"
    leverage = 10
    stoploss = 0.08
    trailing_stop = 0.0
    max_drawdown = 0.35
    allow_position_add = False

    startup_candle_count = 210
    # 状态判别
    er_period = 14
    adx_period = 14
    regime_high = 0.60      # >= 切趋势
    regime_low = 0.40       # <= 切震荡
    # 趋势参数：短期（20/50）与长期（200）分层
    ema_fast = 20
    ema_slow = 50
    ema_long = 200          # 长期趋势锚点，必须 > ema_slow
    long_slope_lookback = 50  # 长期斜率回看（根）
    slope_lookback = 10      # 短期斜率回看（根）
    chandelier_mult = 3.0
    # 震荡参数
    rsi_period = 14
    rsi_oversold = 35
    rsi_overbought = 65
    # 仓位
    exposure_trend = 0.30
    exposure_range = 0.18
    # 趋势态是否开仓：5 年实证显示 BTC 1h 趋势态为负期望（趋势单 -10433 vs 震荡单 +8606），
    # 此类品种应在识别出趋势态时观望，只做有 edge 的震荡态。默认 True，子类可覆盖。
    trend_enabled = True
    # 是否允许开空：BTC 1h 做空为净亏损（-755 vs 做多 +338），子类可关闭
    allow_short = True
    # 趋势反转是否触发离场：BTC 上 trend_reverse 208 笔亏 -2052，子类可关闭
    trend_exit_enabled = True
    min_hold_bars = 2
    time_stop_bars = 240

    def __init__(self) -> None:
        self._ready = False
        self._candles: list[Candle] = []
        self._ind: dict[str, list] = {}
        self._regime = "range"       # 初始按震荡处理
        self._entry_bar = {"long": -1, "short": -1}
        self._stop = {"long": 0.0, "short": 0.0}

    def _ensure(self, candles: list[Candle]) -> None:
        if self._ready:
            return
        self._candles = candles  # 保存引用，供多尺度趋势读取实际价格
        closes = [c.close for c in candles]
        highs = [c.high for c in candles]
        lows = [c.low for c in candles]
        self._ind["ema_fast"] = ema(closes, int(self.ema_fast))
        self._ind["ema_slow"] = ema(closes, int(self.ema_slow))
        self._ind["ema_long"] = ema(closes, int(self.ema_long))
        self._ind["rsi"] = rsi(closes, int(self.rsi_period))
        self._ind["atr"] = atr(highs, lows, closes, 14)
        self._ind["er"] = efficiency_ratio(closes, int(self.er_period))
        a, pdi, mdi = adx(highs, lows, closes, int(self.adx_period))
        self._ind["adx"], self._ind["pdi"], self._ind["mdi"] = a, pdi, mdi
        mid, upper, lower = bollinger(closes, 20, 2.0)
        self._ind["bb_mid"], self._ind["bb_upper"], self._ind["bb_lower"] = mid, upper, lower
        self._ready = True

    @staticmethod
    def _at(s: list, i: int, default: float = 0.0) -> float:
        if 0 <= i < len(s) and s[i] is not None:
            return float(s[i])
        return default

    def _regime_score(self, index: int) -> float:
        """0~1 的趋势分：效率系数与 ADX 各半，带滞回由调用方处理。"""
        er = self._at(self._ind["er"], index)
        adx_v = self._at(self._ind["adx"], index)
        er_n = min(1.0, max(0.0, (er - 0.20) / 0.30))   # ER 0.2→0, 0.5→1
        adx_n = min(1.0, max(0.0, (adx_v - 15.0) / 15.0))  # ADX 15→0, 30→1
        return 0.5 * er_n + 0.5 * adx_n

    def _update_regime(self, index: int) -> str:
        score = self._regime_score(index)
        if score >= float(self.regime_high):
            self._regime = "trend"
        elif score <= float(self.regime_low):
            self._regime = "range"
        # 中间死区：维持原状态（滞回）
        return self._regime

    def long_trend(self, index: int) -> int:
        """长期趋势方向（EMA200 斜率）：+1 上升 / -1 下降 / 0 无。"""
        long = self._at(self._ind["ema_long"], index)
        prev = self._at(self._ind["ema_long"], index - int(self.long_slope_lookback), long)
        slope = long - prev
        if long <= 0:  # 预热不足
            return 0
        price = self._candles[index].close if 0 <= index < len(self._candles) else long
        if slope > 0 and price > long:
            return 1
        if slope < 0 and price < long:
            return -1
        return 0

    def short_trend(self, index: int) -> int:
        """短期趋势方向（EMA20/50 + 斜率 + DI）：+1 / -1 / 0。"""
        fast = self._at(self._ind["ema_fast"], index)
        slow = self._at(self._ind["ema_slow"], index)
        prev = self._at(self._ind["ema_fast"], index - int(self.slope_lookback), fast)
        slope = fast - prev
        pdi = self._at(self._ind["pdi"], index)
        mdi = self._at(self._ind["mdi"], index)
        if fast > slow and slope > 0 and pdi > mdi:
            return 1
        if fast < slow and slope < 0 and mdi > pdi:
            return -1
        return 0

    def _trend_dir(self, index: int) -> int:
        """综合趋势方向：短期与长期一致才给信号；冲突时观望（降噪）。"""
        short = self.short_trend(index)
        long = self.long_trend(index)
        if short == 0:
            return 0
        if long == 0:
            return short  # 长期走平，仅信短期
        return short if short == long else 0  # 长短冲突 → 观望

    def _amount(self, api: Any, price: float) -> float:
        if price <= 0:
            return 0.0
        exp = float(self.exposure_trend) if self._regime == "trend" else float(self.exposure_range)
        return max(0.0, float(api.equity)) * exp / price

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
        self._stop[side] = 0.0

    def _manage(self, api: Any, index: int, price: float) -> None:
        """持仓管理：ATR 吊灯（单调） + 目标利润 + 趋势反转 + 时间止损。"""
        atr_v = self._at(self._ind["atr"], index)
        k = float(self.chandelier_mult)
        for side, attr, is_long in (("long", "long_qty", True), ("short", "short_qty", False)):
            if getattr(api, attr) <= 1e-9:
                continue
            held = index - self._entry_bar[side]
            pnl = self._pnl(api, price, is_long)
            # 吊灯止损单调上移/下移
            if is_long:
                stop = max(self._stop[side], price - k * atr_v) if atr_v > 0 else self._stop[side]
            else:
                stop = min(self._stop[side], price + k * atr_v) if atr_v > 0 and self._stop[side] > 0 else (price + k * atr_v if atr_v > 0 else 0.0)
            self._stop[side] = stop
            direction = self._trend_dir(index)
            trend_gone = (direction < 0) if is_long else (direction > 0)
            reason = None
            if stop > 0 and ((price <= stop) if is_long else (price >= stop)):
                reason = "chandelier"
            elif held > int(self.time_stop_bars):
                reason = "time_stop"
            elif self._regime == "trend" and trend_gone and held >= int(self.min_hold_bars) and bool(self.trend_exit_enabled):
                reason = "trend_reverse"
            elif self._regime == "range" and abs(pnl) >= 0.03 and held >= int(self.min_hold_bars):
                reason = "range_target"
            if reason:
                self._close(api, side, reason)

    def on_bar(self, api: Any, candles: list[Candle], index: int) -> None:
        self._ensure(candles)
        if index < int(self.startup_candle_count):
            return
        price = api.bar_close
        if price <= 0:
            return
        self._update_regime(index)
        self._manage(api, index, price)
        if api.long_qty > 1e-9 or api.short_qty > 1e-9:
            return
        amount = self._amount(api, price)
        if amount <= 0:
            return
        rsi_val = self._at(self._ind["rsi"], index, 50.0)
        lower = self._at(self._ind["bb_lower"], index)
        upper = self._at(self._ind["bb_upper"], index)
        opened = False
        if self._regime == "trend":
            direction = self._trend_dir(index)
            if not bool(self.trend_enabled):  # 该品种趋势态无 edge → 观望
                return
            if direction > 0:
                opened = bool(api.buy(amount=amount, reason="regime_trend_long"))
            elif direction < 0 and bool(self.allow_short):
                opened = bool(api.sellshort(amount=amount, reason="regime_trend_short"))
            side = "long" if direction > 0 else ("short" if direction < 0 and bool(self.allow_short) else None)
        else:  # 震荡：均值回归
            if rsi_val < float(self.rsi_oversold) and price <= lower + self._at(self._ind["atr"], index):
                opened = bool(api.buy(amount=amount, reason="regime_range_long"))
                side = "long"
            elif rsi_val > float(self.rsi_overbought) and price >= upper - self._at(self._ind["atr"], index) and bool(self.allow_short):
                opened = bool(api.sellshort(amount=amount, reason="regime_range_short"))
                side = "short"
            else:
                side = None
        if opened and side:
            self._entry_bar[side] = index
            atr_v = self._at(self._ind["atr"], index)
            self._stop[side] = 0.0 if side == "short" else (price - 2 * atr_v)
