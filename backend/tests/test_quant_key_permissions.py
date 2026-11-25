"""密钥权限校验测试（M9）。

背景：只读密钥永远下单失败，含提现权限的密钥一旦泄露损失更大。
创建/启动实盘实例时应校验密钥能力。
"""

from __future__ import annotations

from app.modules.quant.execution.exchange import validate_trading_permissions


def test_withdrawal_enabled_is_rejected() -> None:
    ok, reason = validate_trading_permissions({"enableWithdrawals": True, "enableSpotAndFilterOrders": True})
    assert ok is False
    assert "提现" in reason


def test_spot_trading_disabled_is_rejected() -> None:
    ok, reason = validate_trading_permissions({"enableWithdrawals": False, "enableSpotAndFilterOrders": False})
    assert ok is False
    assert "现货交易" in reason


def test_valid_trading_key_passes() -> None:
    ok, reason = validate_trading_permissions({"enableWithdrawals": False, "enableSpotAndFilterOrders": True})
    assert ok is True
    assert reason == ""


def test_probe_failure_does_not_block() -> None:
    """查询失败时不阻断，交由后续下单报错，避免因接口抖动无法创建实例。"""
    ok, _reason = validate_trading_permissions(None)
    assert ok is True


def test_missing_spot_flag_defaults_to_allowed() -> None:
    """字段缺失时按允许处理（币安不同账号返回字段可能不同）。"""
    ok, _reason = validate_trading_permissions({"enableWithdrawals": False})
    assert ok is True
