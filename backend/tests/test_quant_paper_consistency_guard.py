"""模拟盘一致性自检：窗口不完整必须显式告警，不能静默通过。

背景：check_paper_consistency 在流水被 1000 条上限截断时返回
consistent=True + replay_complete=False；调用方只看 consistent 会误判"一致"。
本测试锁定一个纯决策助手，据此决定是否需要向用户告警。
"""

from app.modules.quant.execution.consistency import LedgerConsistencyReport, paper_consistency_alert


def _report(*, consistent: bool, complete: bool) -> LedgerConsistencyReport:
    return LedgerConsistencyReport(
        consistent=consistent,
        ledger_qty=1.0, replay_qty=1.0, qty_delta=0.0,
        replay_complete=complete, message="test",
    )


def test_consistent_and_complete_no_alert() -> None:
    """一致且完整：无需告警。"""
    assert paper_consistency_alert(_report(consistent=True, complete=True)) is None


def test_inconsistent_alerts() -> None:
    """不一致：告警。"""
    assert paper_consistency_alert(_report(consistent=False, complete=True)) is not None


def test_truncated_window_alerts_even_when_consistent() -> None:
    """窗口被截断（replay_complete=False）即使判为一致也必须告警。"""
    msg = paper_consistency_alert(_report(consistent=True, complete=False))
    assert msg is not None
    assert "不完整" in msg or "截断" in msg or "窗口" in msg
