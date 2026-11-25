"""账户级全局风控测试（M8）。"""

from __future__ import annotations

from app.modules.quant.execution.account_risk import (
    AccountRiskLimits,
    evaluate_account_risk,
    is_entry_allowed,
)


def test_all_limits_disabled_allows() -> None:
    result = evaluate_account_risk(
        current_equity=10000.0,
        position_notional=99999.0,
        order_notional=99999.0,
        limits=AccountRiskLimits(),
    )
    assert result.decision == "ALLOW"
    assert is_entry_allowed(result)


def test_daily_loss_limit_blocks() -> None:
    limits = AccountRiskLimits(max_daily_loss=500.0, daily_start_equity=10000.0)
    # 当日亏损 600 > 500
    result = evaluate_account_risk(current_equity=9400.0, position_notional=0.0, limits=limits)
    assert result.decision == "BLOCK"
    assert "当日亏损" in result.reason


def test_daily_loss_within_limit_allows() -> None:
    limits = AccountRiskLimits(max_daily_loss=500.0, daily_start_equity=10000.0)
    result = evaluate_account_risk(current_equity=9600.0, position_notional=0.0, limits=limits)
    assert result.decision == "ALLOW"


def test_max_position_notional_blocks() -> None:
    limits = AccountRiskLimits(max_position_notional=5000.0)
    result = evaluate_account_risk(
        current_equity=10000.0, position_notional=4500.0, order_notional=1000.0, limits=limits
    )
    assert result.decision == "BLOCK"
    assert "持仓名义额" in result.reason


def test_max_order_notional_blocks() -> None:
    limits = AccountRiskLimits(max_order_notional=1000.0)
    result = evaluate_account_risk(
        current_equity=10000.0, position_notional=0.0, order_notional=1500.0, limits=limits
    )
    assert result.decision == "BLOCK"
    assert "单笔名义额" in result.reason


def test_position_limit_not_triggered_by_zero_order() -> None:
    limits = AccountRiskLimits(max_position_notional=5000.0)
    result = evaluate_account_risk(current_equity=10000.0, position_notional=4000.0, limits=limits)
    assert result.decision == "ALLOW"


def test_daily_loss_ignored_when_start_equity_missing() -> None:
    """未记录当日起始净值时不判定日亏损，避免误拦。"""
    limits = AccountRiskLimits(max_daily_loss=100.0, daily_start_equity=0.0)
    result = evaluate_account_risk(current_equity=1.0, position_notional=0.0, limits=limits)
    assert result.decision == "ALLOW"
