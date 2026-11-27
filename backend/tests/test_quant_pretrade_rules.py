"""可插拔事前风控规则框架测试（对标 vnpy RiskManager）。

背景：现有 risk.py/account_risk.py/ownership.py 都是静态纯函数，无规则基类、
无"每笔委托前统一拦截"的钩子。本测试锁定：
- 规则协议（check_allowed）
- 内置规则：活动委托上限、每日委托上限、重复报单、单笔规模
- 规则可独立启停
- 装饰器聚合结果（任一拒绝则拒绝）
"""

from app.modules.quant.execution.rules import (
    ActiveOrderLimitRule,
    DailyOrderLimitRule,
    DuplicateOrderRule,
    MaxOrderSizeRule,
    OrderContext,
    RuleRegistry,
    evaluate_rules,
)


def _ctx(**kwargs) -> OrderContext:
    """构造订单上下文。"""
    base = {
        "symbol": "BTCUSDT",
        "side": "buy",
        "qty": 1.0,
        "price": 100.0,
        "active_orders": 0,
        "daily_orders": 0,
        "daily_cancels": 0,
        "recent_order_keys": set(),
        "order_key": "",
    }
    base.update(kwargs)
    return OrderContext(**base)


def test_active_order_limit() -> None:
    """活动委托上限：超过阈值拒绝。"""
    rule = ActiveOrderLimitRule(max_active=3)
    assert rule.check_allowed(_ctx(active_orders=2)).allowed is True
    decision = rule.check_allowed(_ctx(active_orders=5))
    assert decision.allowed is False
    assert "活动委托" in decision.reason


def test_daily_order_limit() -> None:
    """每日委托上限：超过阈值拒绝。"""
    rule = DailyOrderLimitRule(max_orders=10)
    assert rule.check_allowed(_ctx(daily_orders=9)).allowed is True
    assert rule.check_allowed(_ctx(daily_orders=12)).allowed is False


def test_duplicate_order() -> None:
    """重复报单：同 key 已存在则拒绝。"""
    rule = DuplicateOrderRule()
    assert rule.check_allowed(_ctx(order_key="k1", recent_order_keys={"k2"})).allowed is True
    assert rule.check_allowed(_ctx(order_key="k1", recent_order_keys={"k1"})).allowed is False


def test_max_order_size() -> None:
    """单笔规模上限：名义额超阈值拒绝。"""
    rule = MaxOrderSizeRule(max_notional=1000.0)
    assert rule.check_allowed(_ctx(qty=5.0, price=100.0)).allowed is True
    assert rule.check_allowed(_ctx(qty=20.0, price=100.0)).allowed is False


def test_rule_registry_disable() -> None:
    """规则可独立启停。"""
    registry = RuleRegistry()
    registry.register(ActiveOrderLimitRule(max_active=3))
    assert len(registry.check_all(_ctx(active_orders=5))) == 1
    registry.disable(ActiveOrderLimitRule.__name__)
    assert len(registry.check_all(_ctx(active_orders=5))) == 0


def test_evaluate_rules_any_reject() -> None:
    """聚合判定：任一规则拒绝则整体拒绝。"""
    rules = [ActiveOrderLimitRule(max_active=3), MaxOrderSizeRule(max_notional=1000.0)]
    decision = evaluate_rules(rules, _ctx(active_orders=5, qty=20.0, price=100.0))
    assert decision.allowed is False
    assert evaluate_rules(rules, _ctx(active_orders=1, qty=1.0)).allowed is True
