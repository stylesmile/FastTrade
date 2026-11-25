"""账本一致性自检测试（审计 M2/P4）。"""

from __future__ import annotations

from app.modules.quant.execution.consistency import check_ledger_consistency


def test_consistent_when_quantities_match() -> None:
    report = check_ledger_consistency(ledger_long_qty=2.0, replay={"long_qty": 2.0, "complete": True})
    assert report.consistent is True
    assert report.qty_delta == 0.0
    assert "一致" in report.message


def test_inconsistent_when_quantities_differ() -> None:
    report = check_ledger_consistency(ledger_long_qty=3.0, replay={"long_qty": 2.0, "complete": True})
    assert report.consistent is False
    assert report.qty_delta == 1.0
    assert "不一致" in report.message


def test_truncated_window_does_not_claim_inconsistency() -> None:
    """窗口被截断时差异不可作为结论，应判定为"无法判定"而非"不一致"。"""
    report = check_ledger_consistency(ledger_long_qty=3.0, replay={"long_qty": 1.0, "complete": False})
    assert report.consistent is True
    assert report.replay_complete is False
    assert "不完整" in report.message


def test_missing_replay_skips_check() -> None:
    report = check_ledger_consistency(ledger_long_qty=2.0, replay=None)
    assert report.consistent is True
    assert "跳过" in report.message


def test_tolerance_absorbs_float_noise() -> None:
    report = check_ledger_consistency(
        ledger_long_qty=2.0 + 1e-10, replay={"long_qty": 2.0, "complete": True}, tolerance=1e-8
    )
    assert report.consistent is True
