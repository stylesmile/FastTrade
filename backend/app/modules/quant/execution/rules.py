"""可插拔事前风控规则框架（对标 vnpy RiskManager）。

设计：每笔委托在真正下发前经过一组规则校验（`check_allowed`），任一规则拒绝则
拒绝本次下单（平仓/止损通常绕过开仓类规则，由调用方控制）。规则可独立启停、
带参数，注册表统一分发——与 vnpy 的 RuleTemplate + RiskManager 思路一致。

本模块为纯计算，不依赖数据库/网络；活动委托数、每日委托数等计数由调用方
在 OrderContext 中提供（可从 DB/Redis 汇总）。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Protocol


@dataclass(frozen=True)
class OrderContext:
    """一笔待下发委托的上下文 | Context of a pending order.

    属性:
        symbol: 交易对 | Symbol.
        side: buy/sell/sellshort/buycover | Order side.
        qty: 数量 | Quantity.
        price: 参考价 | Reference price.
        active_orders: 当前活动委托数 | Current active order count.
        daily_orders: 当日累计委托数 | Today's order count.
        daily_cancels: 当日累计撤单数 | Today's cancel count.
        recent_order_keys: 近期订单标识集合（查重）| Recent order keys for duplicate detection.
        order_key: 本单标识（查重键）| This order's key.
    """

    symbol: str = ""
    side: str = "buy"
    qty: float = 0.0
    price: float = 0.0
    active_orders: int = 0
    daily_orders: int = 0
    daily_cancels: int = 0
    recent_order_keys: set[str] = field(default_factory=set)
    order_key: str = ""

    @property
    def notional(self) -> float:
        """本单名义额（数量 × 参考价）| Order notional."""
        return max(0.0, float(self.qty)) * max(0.0, float(self.price))


@dataclass(frozen=True)
class RuleDecision:
    """单条规则判定结果 | Decision of one rule."""

    allowed: bool  # 是否放行 | Whether allowed
    reason: str = ""  # 拒绝原因（放行时可为空）| Reject reason

    @classmethod
    def ok(cls) -> RuleDecision:
        """放行结果 | Allow result."""
        return cls(allowed=True, reason="")

    @classmethod
    def reject(cls, reason: str) -> RuleDecision:
        """拒绝结果 | Reject result."""
        return cls(allowed=False, reason=reason)


class RiskRule(Protocol):
    """风控规则协议 | Risk rule protocol."""

    enabled: bool  # 是否启用 | Enabled flag

    def check_allowed(self, ctx: OrderContext) -> RuleDecision:
        """校验一笔委托 | Check one order."""
        ...

    def name(self) -> str:
        """规则名称（用于启停）| Rule name for enable/disable."""
        ...


class _RuleBase:
    """规则基类：提供默认启停与名称 | Base rule with default enable/name."""

    enabled: bool = True

    def name(self) -> str:
        """规则名默认为类名 | Rule name defaults to class name."""
        return type(self).__name__


class ActiveOrderLimitRule(_RuleBase):
    """活动委托数上限：超过阈值拒绝开仓（对标 vnpy ActiveOrderRule）。"""

    def __init__(self, max_active: int = 20) -> None:
        """初始化：设定活动委托上限。"""
        self.max_active = max(0, int(max_active))  # 上限 | Limit

    def check_allowed(self, ctx: OrderContext) -> RuleDecision:
        """校验活动委托数。"""
        if self.max_active > 0 and ctx.active_orders >= self.max_active:  # 达到上限 | Limit reached
            return RuleDecision.reject(f"活动委托数 {ctx.active_orders} 已达上限 {self.max_active}")  # 拒绝 | Reject
        return RuleDecision.ok()  # 放行 | Allow


class DailyOrderLimitRule(_RuleBase):
    """每日委托数上限：超过阈值拒绝（对标 vnpy DailyOrderRule）。"""

    def __init__(self, max_orders: int = 100) -> None:
        """初始化：设定每日委托上限。"""
        self.max_orders = max(0, int(max_orders))  # 上限 | Limit

    def check_allowed(self, ctx: OrderContext) -> RuleDecision:
        """校验当日委托数。"""
        if self.max_orders > 0 and ctx.daily_orders >= self.max_orders:  # 达到上限 | Limit reached
            return RuleDecision.reject(f"当日委托数 {ctx.daily_orders} 已达上限 {self.max_orders}")  # 拒绝 | Reject
        return RuleDecision.ok()  # 放行 | Allow


class DuplicateOrderRule(_RuleBase):
    """重复报单拦截：同标识近期已存在则拒绝（对标 vnpy DuplicateOrderRule）。"""

    def check_allowed(self, ctx: OrderContext) -> RuleDecision:
        """校验是否重复报单。"""
        if ctx.order_key and ctx.order_key in ctx.recent_order_keys:  # 已存在相同标识 | Duplicate key
            return RuleDecision.reject(f"重复报单：{ctx.order_key}")  # 拒绝 | Reject
        return RuleDecision.ok()  # 放行 | Allow


class MaxOrderSizeRule(_RuleBase):
    """单笔委托规模上限：名义额超阈值拒绝（对标 vnpy OrderSizeRule）。"""

    def __init__(self, max_notional: float = 0.0) -> None:
        """初始化：设定单笔名义额上限（0 表示不启用）。"""
        self.max_notional = max(0.0, float(max_notional))  # 上限 | Limit

    def check_allowed(self, ctx: OrderContext) -> RuleDecision:
        """校验单笔名义额。"""
        if self.max_notional > 0 and ctx.notional > self.max_notional:  # 超过上限 | Above limit
            return RuleDecision.reject(f"单笔名义额 {ctx.notional:.4g} 超过上限 {self.max_notional:.4g}")  # 拒绝 | Reject
        return RuleDecision.ok()  # 放行 | Allow


class RuleRegistry:
    """规则注册表：统一分发校验，支持独立启停 | Registry dispatching checks with enable/disable."""

    def __init__(self) -> None:
        """初始化空注册表。"""
        self._rules: list[RiskRule] = []  # 规则列表 | Rule list

    def register(self, rule: RiskRule) -> None:
        """注册一条规则。"""
        self._rules.append(rule)  # 追加 | Append

    def disable(self, rule_name: str) -> None:
        """按名称禁用规则（幂等）。"""
        for rule in self._rules:  # 遍历 | Iterate
            if rule.name() == rule_name:  # 命中 | Match
                rule.enabled = False  # 禁用 | Disable

    def enable(self, rule_name: str) -> None:
        """按名称启用规则（幂等）。"""
        for rule in self._rules:  # 遍历 | Iterate
            if rule.name() == rule_name:  # 命中 | Match
                rule.enabled = True  # 启用 | Enable

    def check_all(self, ctx: OrderContext) -> list[RuleDecision]:
        """返回所有启用规则的判定（含放行与拒绝）。"""
        return [rule.check_allowed(ctx) for rule in self._rules if rule.enabled]  # 仅启用规则 | Enabled rules only


def evaluate_rules(rules: list[RiskRule], ctx: OrderContext) -> RuleDecision:
    """聚合判定：任一启用规则拒绝则整体拒绝，否则放行。"""
    for rule in rules:  # 逐条检查 | Check each
        if not getattr(rule, "enabled", True):  # 跳过禁用 | Skip disabled
            continue  # 下一条 | Next
        decision = rule.check_allowed(ctx)  # 校验 | Check
        if not decision.allowed:  # 有规则拒绝 | A rule rejected
            return decision  # 返回拒绝 | Return reject
    return RuleDecision.ok()  # 全部放行 | All allow
