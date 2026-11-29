"""双向趋势网格合约策略的公共基类（供 BTC/ETH/XAU 三个策略复用）。

迁移自 freqtrade 的 TrendGridProDualV2Futures：
- 长周期趋势体制（EMA50/EMA200 关系 + EMA200 斜率）自动选择做多/做空；
- 顺体制的回踩/反弹入场，配合 RSI 与布林中轨过滤追高杀跌；
- ATR 自适应的网格加仓（逆势小步加仓，权重递减，控制尾部风险）；
- 目标利润 / 趋势破坏 / 时间止损 / 回撤熔断四位一体的离场；
- 10 倍杠杆（由回测/实例层注入，本类声明推荐值）与完整风控契约。

本文件以 ``_`` 开头，策略加载器会跳过它；三个具体策略文件通过把它加入
sys.path 后导入基类，各自只需声明品种相关的参数与显示名。
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

# 让动态加载的策略文件能 import 同目录的公共模块（加载器用 spec_from_file_location，
# 不会自动把策略目录加入 sys.path）。
_STRATEGY_DIR = str(Path(__file__).resolve().parent)
if _STRATEGY_DIR not in sys.path:
    sys.path.insert(0, _STRATEGY_DIR)

from app.modules.quant.strategy.api import Candle, Strategy  # noqa: E402
from app.modules.quant.strategy.indicators import atr, bollinger, ema, rsi  # noqa: E402


class GridTrendFuturesBase(Strategy):
    """双向趋势网格合约策略基类（事件模式，多空自适应）。"""

    # ---- 框架元信息 ----
    timeframe = "1h"
    startup_candle_count = 310  # 覆盖 EMA200 与最长 slope_lookback(300) 预热
    leverage = 10  # 推荐杠杆：回测/实例层按此值注入
    allow_position_add = True  # 开启网格加仓

    # ---- 风控契约（引擎读取，回测/模拟/实盘统一生效）----
    # 参数经 2025-2026 真实行情三轮参数寻优确定（见 docs/quant/17）：
    # 窄止损(1.8~4%)在熊市噪音中被反复扫损、手续费侵蚀严重；宽止损+高盈亏比+小敞口
    # 才能把胜率从 ~20% 提到 40%+ 并显著跑赢买入持有。
    stoploss = 0.04  # 固定止损 4%（由子类按品种微调）
    # 关键优化：关闭移动止损。旧版 3% 移动止损让赢家只锁 3%、亏家吃满 4~6%，
    # 目标利润 15% 全年几乎从不触发（BTC/ETH 0 次止盈），形成"截断利润、放任亏损"
    # 的负期望。真实数据扫描显示关闭移动止损后三品种均可转正。
    trailing_stop = 0.0
    max_drawdown = 0.50  # 净值回撤 50% 熔断（仅防灾难，不因正常波动永久停手）

    # ---- 名义敞口：按账户净值的比例（与杠杆无关）----
    # 关键修正：api.buy(ratio=...) 的预算 = 可用保证金×杠杆，10 倍杠杆会把首层
    # 30% 放大成 3 倍账户名义，4% 反转就亏 12% 账户。这里改用 amount= 直接按
    # 账户净值 × exposure 计算名义数量，杠杆只影响保证金占用/强平价，不改变敞口。
    exposure = 0.25  # 全部网格层的总名义敞口上限（占账户净值）

    # ---- 可调参数（optimizer 通过动态子类覆盖）----
    slope_lookback = 200  # EMA200 斜率回看根数：长周期确认，过滤熊市假反弹
    ema_fast = 50
    ema_slow = 200
    rsi_long = 48  # 做多：RSI 低于该值视为回踩
    rsi_short = 55  # 做空：RSI 高于该值视为反弹
    vol_min = 0.003  # ATR% 下限（过滤死水行情）
    vol_max = 0.08  # ATR% 上限（过滤异常波动）
    atr_grid_mult = 1.2  # 网格步长 = ATR% × 该倍数
    grid_step_min = 0.008
    grid_step_max = 0.035
    max_layers = 2  # 最多加仓 2 次（总计 3 层）：熊市中少加仓，避免越加越亏
    grid_weights = (0.40, 0.35, 0.25)  # 各层资金占比，总和 1.0
    target_profit = 0.08  # 目标利润率（按净值口径）：由子类按品种微调，必须可达
    time_stop_bars = 500  # 持仓超过 N 根且收益未达标才离场（避免过早砍在震荡中）
    time_stop_min_profit = 0.005
    trend_break_buffer = 0.01  # 趋势破坏缓冲

    def __init__(self) -> None:
        """初始化策略运行时状态（网格层数/加仓价/入场下标）。"""
        self._ready = False
        self._ind: dict[str, list[float | None]] = {}
        self._layer = {"long": 0, "short": 0}
        self._last_add = {"long": 0.0, "short": 0.0}
        self._entry_bar = {"long": -1, "short": -1}

    def _layer_amount(self, api: Any, price: float, layer: int) -> float:
        """按账户净值 × 总敞口 × 该层权重计算名义数量（与杠杆倍数无关）。

        用 amount= 而非 ratio= 下单，避免 10 倍杠杆把 ratio 预算放大成数倍账户名义。
        """
        if price <= 0:
            return 0.0
        equity = max(0.0, float(api.equity))
        weight = float(self.grid_weights[min(layer, len(self.grid_weights) - 1)])
        return equity * float(self.exposure) * weight / price

    # ------------------------------------------------------------------
    # 指标：一次性预计算全序列并缓存，之后按 index 读取（因果指标，无未来函数）
    # ------------------------------------------------------------------
    def _ensure_indicators(self, candles: list[Candle]) -> None:
        """首次回调时计算全部指标序列，后续直接复用，避免 O(n^2) 重算。"""
        if self._ready:
            return
        closes = [c.close for c in candles]
        highs = [c.high for c in candles]
        lows = [c.low for c in candles]
        self._ind = {
            "ema_fast": ema(closes, int(self.ema_fast)),
            "ema_slow": ema(closes, int(self.ema_slow)),
            "rsi": rsi(closes, 14),
            "atr": atr(highs, lows, closes, 14),
        }
        mid, upper, lower = bollinger(closes, 20, 2.0)
        self._ind["bb_mid"] = mid
        self._ind["bb_upper"] = upper
        self._ind["bb_lower"] = lower
        self._ready = True

    @staticmethod
    def _at(series: list[float | None], index: int, default: float = 0.0) -> float:
        """安全读取序列下标，None/越界返回默认值。"""
        if 0 <= index < len(series) and series[index] is not None:
            return float(series[index])
        return default

    def _unrealized_pct(self, api: Any, price: float, is_long: bool) -> float:
        """按持仓均价计算未实现收益率（正数表示盈利）。"""
        pos = api.position
        if is_long:
            cost = float(pos.get("long_cost", 0.0) or 0.0)
            return (price - cost) / cost if cost > 0 else 0.0
        proceeds = float(pos.get("short_proceeds", 0.0) or 0.0)
        return (proceeds - price) / proceeds if proceeds > 0 else 0.0

    def _regime(self, index: int) -> tuple[bool, bool]:
        """返回 (多头体制, 空头体制)：由 EMA 快慢关系与 EMA200 斜率共同确认。"""
        slow = self._ind["ema_slow"]
        fast = self._ind["ema_fast"]
        lookback = max(1, int(self.slope_lookback))
        slow_now = self._at(slow, index)
        slow_prev = self._at(slow, index - lookback, slow_now)
        slope = slow_now - slow_prev
        fast_now = self._at(fast, index)
        bull = fast_now > slow_now and slope > 0
        bear = fast_now < slow_now and slope < 0
        return bull, bear

    def _vol_ok(self, index: int, price: float) -> bool:
        """ATR 波动率是否落在可交易区间。"""
        atr_val = self._at(self._ind["atr"], index)
        if atr_val <= 0 or price <= 0:
            return False
        atr_pct = atr_val / price
        return float(self.vol_min) <= atr_pct <= float(self.vol_max)

    def _grid_step(self, index: int, price: float) -> float:
        """按 ATR 计算网格步长并裁剪到 [min, max]。"""
        atr_val = self._at(self._ind["atr"], index)
        if atr_val <= 0 or price <= 0:
            return float(self.grid_step_min)
        step = (atr_val / price) * float(self.atr_grid_mult)
        return min(float(self.grid_step_max), max(float(self.grid_step_min), step))

    def _reset(self, side: str) -> None:
        """平仓后重置该方向的网格状态。"""
        self._layer[side] = 0
        self._last_add[side] = 0.0
        self._entry_bar[side] = -1

    def _close_side(self, api: Any, side: str, reason: str) -> None:
        """按方向平仓并重置状态。"""
        if side == "long":
            api.sell(reason=reason)
        else:
            api.buycover(reason=reason)
        self._reset(side)

    # ------------------------------------------------------------------
    # 主回调
    # ------------------------------------------------------------------
    def on_bar(self, api: Any, candles: list[Candle], index: int) -> None:
        """逐根 K 线：先管持仓（止盈/破坏/时间止损/网格加仓），再找新入场。"""
        self._ensure_indicators(candles)
        if index < int(self.startup_candle_count):
            return
        price = api.bar_close
        if price <= 0:
            return
        bull, bear = self._regime(index)

        # ---------------- 持仓管理 ----------------
        if api.long_qty > 1e-9:
            pnl = self._unrealized_pct(api, price, True)
            held = index - self._entry_bar["long"]
            if pnl >= float(self.target_profit):
                self._close_side(api, "long", "grid_take_profit")
            elif bear:
                self._close_side(api, "long", "trend_break_exit")
            elif held > int(self.time_stop_bars) and pnl < float(self.time_stop_min_profit):
                self._close_side(api, "long", "time_stop_exit")
            else:
                self._maybe_add(api, index, price, "long")
        elif api.short_qty > 1e-9:
            pnl = self._unrealized_pct(api, price, False)
            held = index - self._entry_bar["short"]
            if pnl >= float(self.target_profit):
                self._close_side(api, "short", "grid_take_profit")
            elif bull:
                self._close_side(api, "short", "trend_break_exit")
            elif held > int(self.time_stop_bars) and pnl < float(self.time_stop_min_profit):
                self._close_side(api, "short", "time_stop_exit")
            else:
                self._maybe_add(api, index, price, "short")

        # ---------------- 新入场 ----------------
        if api.long_qty > 1e-9 or api.short_qty > 1e-9:
            return
        if not self._vol_ok(index, price):
            return
        rsi_val = self._at(self._ind["rsi"], index, 50.0)
        slow = self._at(self._ind["ema_slow"], index)
        bb_mid = self._at(self._ind["bb_mid"], index, price)
        amount = self._layer_amount(api, price, 0)
        if amount <= 0:
            return
        if bull and price > slow and (rsi_val < float(self.rsi_long) or price < bb_mid):
            if api.buy(amount=amount, reason="grid_long_init"):
                self._layer["long"] = 0
                self._last_add["long"] = price
                self._entry_bar["long"] = index
        elif bear and price < slow and (rsi_val > float(self.rsi_short) or price > bb_mid):
            if api.sellshort(amount=amount, reason="grid_short_init"):
                self._layer["short"] = 0
                self._last_add["short"] = price
                self._entry_bar["short"] = index

    def _maybe_add(self, api: Any, index: int, price: float, side: str) -> None:
        """逆势走满一格且趋势未破坏时，按递减权重加仓一层。"""
        layer = self._layer[side]
        if layer >= int(self.max_layers):
            return
        step = self._grid_step(index, price)
        last = self._last_add[side] or price
        moved_against = price <= last * (1 - step) if side == "long" else price >= last * (1 + step)
        if not moved_against:
            return
        bull, bear = self._regime(index)
        if side == "long" and bear:
            return
        if side == "short" and bull:
            return
        amount = self._layer_amount(api, price, layer + 1)
        if amount <= 0:
            return
        if side == "long":
            ok = api.buy(amount=amount, reason=f"grid_long_add_{layer + 1}")
        else:
            ok = api.sellshort(amount=amount, reason=f"grid_short_add_{layer + 1}")
        if ok:
            self._layer[side] = layer + 1
            self._last_add[side] = price
