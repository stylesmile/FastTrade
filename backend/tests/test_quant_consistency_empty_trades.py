"""一致性自检：账本有持仓但完全无成交流水时不得判为"一致"。

背景：崩溃丢流水、或账本被手工篡改后，可能出现"账本记着持仓、流水却一条没有"
的不可能状态。旧实现把「无流水」统一当成「无法判定」并返回 consistent=True，
若调用方直接读取 consistent（而非 paper_consistency_alert）就会放过该漂移。
空仓无流水仍是合法的初始状态，保持原行为。
"""

from app.modules.quant.execution.consistency import (
    LedgerConsistencyReport,
    check_paper_consistency,
    paper_consistency_alert,
)


def _report_from_empty_trades(long_qty: float, short_qty: float = 0.0) -> LedgerConsistencyReport:
    """用空流水复算指定账本持仓。"""
    return check_paper_consistency(ledger_long_qty=long_qty, ledger_short_qty=short_qty, trades=[])


def test_empty_trades_with_long_position_is_inconsistent() -> None:
    """账本有多头、流水为空 → 判定不一致。"""
    report = _report_from_empty_trades(long_qty=5.0)
    assert report.consistent is False, "有持仓却无流水应判不一致，而不是视为一致"
    assert report.replay_complete is False, "无流水时复算窗口不完整"
    assert "无成交流水" in report.message


def test_empty_trades_with_short_position_is_inconsistent() -> None:
    """账本有空头、流水为空 → 判定不一致。"""
    report = _report_from_empty_trades(long_qty=0.0, short_qty=3.0)
    assert report.consistent is False
    assert "无成交流水" in report.message


def test_empty_trades_flat_ledger_stays_consistent() -> None:
    """账本空仓、流水为空 → 合法的初始状态，保持原行为。"""
    report = _report_from_empty_trades(long_qty=0.0)
    assert report.consistent is True
    assert report.replay_complete is False


def test_empty_trades_with_position_triggers_alert() -> None:
    """有持仓无流水必须触发告警（两个入口都应能发现）。"""
    report = _report_from_empty_trades(long_qty=5.0)
    assert paper_consistency_alert(report) is not None
