"""持仓归属守卫单元测试（纯计算，不依赖 conftest）。"""

from __future__ import annotations

from app.modules.quant.execution.ownership import (
    OwnershipSnapshot,
    evaluate_ownership,
    is_entry_allowed,
)


def test_fully_allocated_position_allows() -> None:
    result = evaluate_ownership(OwnershipSnapshot(account_qty=10, allocated_qty=10))
    assert result.decision == "ALLOW"
    assert is_entry_allowed(result)
    assert result.unknown_qty == 0.0


def test_protected_position_counts_as_allocated() -> None:
    result = evaluate_ownership(OwnershipSnapshot(account_qty=10, allocated_qty=6, protected_qty=4))
    assert result.decision == "ALLOW"
    assert result.unknown_qty == 0.0


def test_large_unknown_position_blocks_entry() -> None:
    # 账户 100，策略分配 60，未知 40 > 5% → BLOCK
    result = evaluate_ownership(OwnershipSnapshot(account_qty=100, allocated_qty=60))
    assert result.decision == "BLOCK"
    assert not is_entry_allowed(result)
    assert result.unknown_qty == 40.0


def test_small_unknown_within_tolerance_allows() -> None:
    # 账户 100，未知 1（1% < 5%）→ ALLOW
    result = evaluate_ownership(OwnershipSnapshot(account_qty=100, allocated_qty=99))
    assert result.decision == "ALLOW"
    assert result.unknown_qty == 1.0


def test_custom_ratio_threshold() -> None:
    snapshot = OwnershipSnapshot(account_qty=100, allocated_qty=99)
    strict = evaluate_ownership(snapshot, max_unknown_ratio=0.005)
    assert strict.decision == "BLOCK"


def test_negative_unknown_allows_with_warning() -> None:
    # 策略分配超过账户（快照滞后）→ 允许退出类操作
    result = evaluate_ownership(OwnershipSnapshot(account_qty=5, allocated_qty=10))
    assert result.decision == "ALLOW"
    assert "滞后" in result.reason


def test_tolerance_absorbs_floating_noise() -> None:
    result = evaluate_ownership(OwnershipSnapshot(account_qty=1.0, allocated_qty=1.0 + 1e-9, tolerance=1e-8))
    assert result.decision == "ALLOW"
    assert result.unknown_qty == 0.0


def test_negative_ratio_raises() -> None:
    try:
        evaluate_ownership(OwnershipSnapshot(account_qty=1, allocated_qty=1), max_unknown_ratio=-0.1)
    except ValueError:
        pass
    else:
        raise AssertionError("负比例应报错")
