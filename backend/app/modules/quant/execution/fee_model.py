"""手续费模型：开/平/平今 + maker/taker 差异化费率（对比 vnpy 的不足补齐）。

背景 | Background:
    原实现只有账户级单一 `fee_rate`，手续费按 ``成交额 × 费率`` 计算
    （`execution/base.py` 的 ``fee = notional * self.fee_rate``）。这无法表达：
    - 期货常见的**按手固定费用**（每手 3 元）；
    - **开仓/平仓/平今** 差异化费率（国内期货平今常免费或加收）；
    - 加密交易所的 **maker/taker** 双费率（挂单与吃单不同）。

    vnpy 同样只有引擎级标量 `rate`，`Offset` 不参与计费，也没有 maker/taker。
    因此这三项是两者共同的空白，本模块用于补齐。

设计 | Design:
    - 纯函数 + 不可变数据类，不依赖数据库与网络；
    - 默认值（``FeeSchedule()``）与原行为等价：比例计费、开平均同、无 maker 区分，
      因此**接入后不改变既有回测结果**；
    - 费率表可按交易对覆盖（``FeeSchedule.by_symbol``），支持多品种。

This module complements the account-level scalar fee rate with per-offset and maker/taker
rates. The default schedule reproduces the legacy behaviour exactly, so adopting it does
not change existing backtest results.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal

# 订单动作分类：开仓 / 平仓 / 平今（期货日内平仓）| Order action classes
FeeAction = Literal["open", "close", "close_today"]


@dataclass(frozen=True)
class FeeRate:
    """单个场景的费率定义 | Fee definition for one action.

    属性:
        rate: 比例费率（成交额占比）。例如 0.0004 表示万分之四。
        per_unit: 按数量固定费用（每单位计价币）。例如期货每手 3 元。
        maker_rate: maker 比例费率；None 表示与 taker 相同。
        maker_per_unit: maker 固定费用；None 表示与 taker 相同。
    """

    rate: float = 0.0
    per_unit: float = 0.0
    maker_rate: float | None = None
    maker_per_unit: float | None = None

    def fee(self, *, notional: float, qty: float, is_maker: bool = False) -> float:
        """计算本场景的手续费。

        参数:
            notional: 成交额（成交价 × 数量）。
            qty: 成交数量。
            is_maker: 是否为挂单（maker）成交。

        返回:
            float: 手续费金额（非负）。
        """
        if is_maker and (self.maker_rate is not None or self.maker_per_unit is not None):
            rate = self.maker_rate if self.maker_rate is not None else self.rate
            per_unit = self.maker_per_unit if self.maker_per_unit is not None else self.per_unit
        else:
            rate = self.rate
            per_unit = self.per_unit
        total = max(0.0, float(notional)) * float(rate) + max(0.0, float(qty)) * float(per_unit)
        return max(0.0, total)


@dataclass(frozen=True)
class FeeSchedule:
    """一个交易对的完整费率表 | Complete fee schedule for one symbol.

    属性:
        open: 开仓费率。
        close: 平仓费率。
        close_today: 平今费率；None 表示复用 ``close``。
        by_symbol: 按交易对覆盖的费率表（key 为大写交易对，如 ``BTCUSDT``）。
    """

    open: FeeRate = field(default_factory=FeeRate)
    close: FeeRate = field(default_factory=FeeRate)
    close_today: FeeRate | None = None
    by_symbol: dict[str, FeeSchedule] = field(default_factory=dict)

    def for_symbol(self, symbol: str | None) -> FeeSchedule:
        """取指定交易对的费率表（无覆盖时返回自身）。

        参数:
            symbol: 交易对，可含 ``/`` 或 ``_`` 分隔符。

        返回:
            FeeSchedule: 该交易对生效的费率表。
        """
        if not symbol or not self.by_symbol:
            return self
        key = str(symbol).replace("/", "").replace("_", "").upper()
        return self.by_symbol.get(key, self)

    def rate_for(self, action: FeeAction) -> FeeRate:
        """按动作取费率（平今缺失时回退到平仓）。

        参数:
            action: 动作分类。

        返回:
            FeeRate: 对应费率。
        """
        if action == "open":
            return self.open
        if action == "close_today":
            return self.close_today if self.close_today is not None else self.close
        return self.close

    def fee(
        self,
        *,
        action: FeeAction,
        notional: float,
        qty: float,
        is_maker: bool = False,
        symbol: str | None = None,
    ) -> float:
        """计算一笔成交的手续费。

        参数:
            action: 动作分类（open/close/close_today）。
            notional: 成交额。
            qty: 成交数量。
            is_maker: 是否 maker 成交。
            symbol: 交易对（用于按品种覆盖）。

        返回:
            float: 手续费金额。
        """
        return self.for_symbol(symbol).rate_for(action).fee(notional=notional, qty=qty, is_maker=is_maker)


def action_from_reason(reason: str, *, is_buy: bool, has_long: bool = False, has_short: bool = False) -> FeeAction:
    """从下单原因与当前持仓推断动作分类。

    目的 | Purpose:
        `OrderRequest.reason` 已携带 ``entry_long``/``entry_short``/``exit_long``/``exit_short``
        等语义，据此区分开仓与平仓。但策略可能不传 reason（默认空串），此时需要结合
        当前持仓判断：卖出且有持仓 → 平仓；买入且有空头 → 平仓。否则按开仓处理。

    参数:
        reason: 下单原因字符串。
        is_buy: 是否买入方向（buy/buycover）。
        has_long: 当前是否持有多头。
        has_short: 当前是否持有空头。

    返回:
        FeeAction: 动作分类。
    """
    text = str(reason or "").lower()
    if "close_today" in text or "closetoday" in text or "平今" in text:
        return "close_today"
    if "exit" in text or "stop" in text or "liquidat" in text or "close" in text or "平" in text:
        return "close"
    if "entry" in text or "open" in text or "开" in text:
        return "open"
    # reason 缺失时按持仓推断：卖出且有持多 → 平仓；买入且有持空 → 平仓
    # When the reason is absent, infer from the position: selling against a long (or buying
    # against a short) is a close; otherwise it opens a position.
    if not is_buy and has_long:
        return "close"
    if is_buy and has_short:
        return "close"
    return "open"
