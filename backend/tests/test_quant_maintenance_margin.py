"""维持保证金率快照恢复的回归测试（审计 B5）。

背景：
    ``AccountLedger.from_snapshot`` 用 ``value or DEFAULT`` 读取维持保证金率，
    当用户显式设置为 0（等价于关闭强平保护）时，0 被当成假值吞掉、回退成 0.005，
    导致创建时设 0 无效。用显式 None 判断修复。
"""

from app.modules.quant.execution.base import DEFAULT_MAINTENANCE_MARGIN_RATE, AccountLedger


def test_zero_maintenance_margin_survives_snapshot() -> None:
    """显式设置的 mm=0 必须随快照恢复，不能被 or 吞成默认值。"""
    ledger = AccountLedger(10000.0, maintenance_margin_rate=0.0)
    assert ledger.maintenance_margin_rate == 0.0
    snapshot = ledger.snapshot()
    restored = AccountLedger.from_snapshot(snapshot)
    assert restored.maintenance_margin_rate == 0.0, "mm=0 应被保留，而非回退到默认值"


def test_nonzero_maintenance_margin_survives_snapshot() -> None:
    """非零值正常恢复。"""
    ledger = AccountLedger(10000.0, maintenance_margin_rate=0.02)
    restored = AccountLedger.from_snapshot(ledger.snapshot())
    assert restored.maintenance_margin_rate == 0.02


def test_missing_maintenance_margin_falls_back_to_default() -> None:
    """旧快照缺字段时仍回退默认值，保持向前兼容。"""
    restored = AccountLedger.from_snapshot({})
    assert restored.maintenance_margin_rate == DEFAULT_MAINTENANCE_MARGIN_RATE
