"""L1：事前风控规则接线（最小可用）。

- default_pretrade_rules()：按配置构造规则集（默认全关，与旧行为兼容）
- evaluate_pretrade(ctx, rules)：纯包装，返回是否放行
- 配置 QUANT_PRETRADE_MAX_ORDER_NOTIONAL / MAX_ACTIVE_ORDERS 控制阈值
"""

from app.config.setting import settings
from app.modules.quant.execution.rules import OrderContext
from app.modules.quant.runtime.service import default_pretrade_rules, evaluate_pretrade


def test_default_rules_disabled_when_no_config() -> None:
    """无配置时规则集为空（全放行，兼容历史）。"""
    rules = default_pretrade_rules()
    assert rules == []


def test_evaluate_pretrade_allows_empty() -> None:
    """空规则集放行。"""
    allowed, reason = evaluate_pretrade(OrderContext(symbol="BTCUSDT", qty=1, price=100), [])
    assert allowed is True
    assert reason == ""


def test_max_notional_rule_blocks() -> None:
    """单笔名义额超阈值拒绝。"""
    from app.modules.quant.execution.rules import MaxOrderSizeRule

    allowed, reason = evaluate_pretrade(
        OrderContext(symbol="BTCUSDT", side="buy", qty=10, price=100),
        [MaxOrderSizeRule(max_notional=500.0)],
    )
    assert allowed is False
    assert "名义额" in reason


def test_setting_has_pretrade_config() -> None:
    """配置项存在。"""
    assert hasattr(settings, "QUANT_PRETRADE_MAX_ORDER_NOTIONAL")
    assert hasattr(settings, "QUANT_PRETRADE_MAX_ACTIVE_ORDERS")
