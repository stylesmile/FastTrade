"""生产链路资金费定时结算测试（G6）。

背景：funding_rate 默认 0，调度器与手动 tick 都不传，apply_funding 只在单测调用，
生产环境资金费恒为 0。修复：基于账户快照的 last_funding_time 判断是否到结算时点，
到点则把配置的费率传给 run_tick，并在成功后标记。
"""

from datetime import UTC, datetime

from app.modules.quant.runtime.service import funding_settlement_due, mark_funding_settled


def test_due_when_never_settled() -> None:
    """从未结算过时应触发（首次结算）。"""
    assert funding_settlement_due({}, rate=0.0001, interval_hours=8, now=datetime(2024, 1, 1, tzinfo=UTC)) is True


def test_not_due_when_rate_disabled() -> None:
    """费率为 0 时不结算（防护默认关闭）。"""
    assert funding_settlement_due({}, rate=0.0, interval_hours=8, now=datetime(2024, 1, 1, tzinfo=UTC)) is False


def test_not_due_within_interval() -> None:
    """距上次结算不足间隔时不触发。"""
    account = {"last_funding_time": "2024-01-01T00:00:00+00:00"}
    assert funding_settlement_due(account, rate=0.0001, interval_hours=8, now=datetime(2024, 1, 1, 4, tzinfo=UTC)) is False


def test_due_after_interval() -> None:
    """距上次结算超过间隔时触发。"""
    account = {"last_funding_time": "2024-01-01T00:00:00+00:00"}
    assert funding_settlement_due(account, rate=0.0001, interval_hours=8, now=datetime(2024, 1, 1, 9, tzinfo=UTC)) is True


def test_mark_settled_records_time() -> None:
    """结算后标记时间。"""
    now = datetime(2024, 1, 1, 8, tzinfo=UTC)
    account = mark_funding_settled({}, now)
    assert account["last_funding_time"] == now.isoformat()
