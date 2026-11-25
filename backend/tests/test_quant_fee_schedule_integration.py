"""分层费率接入账本主路径测试。

背景：`FeeSchedule` 若只能手动调用，就无法在真实回测中生效。
本测试锁定「账本持有费率表 → execute 自动按动作/maker/品种计费」的契约。
"""

from __future__ import annotations

import pytest

from app.modules.quant.execution.base import AccountLedger, OrderRequest
from app.modules.quant.execution.fee_model import FeeRate, FeeSchedule


def _ledger(schedule: FeeSchedule | None = None) -> AccountLedger:
    return AccountLedger(
        initial_cash=100000.0,
        fee_rate=0.001,  # 标量兜底费率 | Scalar fallback rate
        slippage=0.0,
        leverage=1.0,
        fee_schedule=schedule,
    )


def test_without_schedule_uses_scalar_rate() -> None:
    """不传费率表时保持旧行为（标量费率）。"""
    ledger = _ledger(None)
    fill = ledger.execute(OrderRequest(side="buy", qty=1.0, signal_price=100.0, reason="entry_long"), 100.0)
    assert fill is not None
    assert fill.fee == pytest.approx(0.1)  # 100 × 0.001


def test_schedule_applies_open_rate() -> None:
    schedule = FeeSchedule(open=FeeRate(rate=0.0004), close=FeeRate(rate=0.001))
    ledger = _ledger(schedule)
    fill = ledger.execute(OrderRequest(side="buy", qty=1.0, signal_price=100.0, reason="entry_long"), 100.0)
    assert fill is not None
    assert fill.fee == pytest.approx(0.04)  # 开仓用 0.0004，而非标量 0.001


def test_schedule_applies_close_rate() -> None:
    """平仓按 close 费率：需先有持仓。"""
    schedule = FeeSchedule(open=FeeRate(rate=0.0004), close=FeeRate(rate=0.002))
    ledger = _ledger(schedule)
    ledger.execute(OrderRequest(side="buy", qty=1.0, signal_price=100.0, reason="entry_long"), 100.0)
    fill = ledger.execute(OrderRequest(side="sell", qty=1.0, signal_price=100.0, reason="exit_long"), 100.0)
    assert fill is not None
    assert fill.fee == pytest.approx(0.2)  # 平仓用 0.002


def test_schedule_close_today_free() -> None:
    """平今免费（国内期货常见）。"""
    schedule = FeeSchedule(
        open=FeeRate(rate=0.0001),
        close=FeeRate(rate=0.001),
        close_today=FeeRate(rate=0.0),
    )
    ledger = _ledger(schedule)
    ledger.execute(OrderRequest(side="buy", qty=1.0, signal_price=100.0, reason="entry_long"), 100.0)
    fill = ledger.execute(
        OrderRequest(side="sell", qty=1.0, signal_price=100.0, reason="close_today"), 100.0
    )
    assert fill is not None
    assert fill.fee == 0.0


def test_schedule_maker_rate() -> None:
    schedule = FeeSchedule(open=FeeRate(rate=0.0004, maker_rate=0.0002))
    ledger = _ledger(schedule)
    fill = ledger.execute(
        OrderRequest(side="buy", qty=1.0, signal_price=100.0, reason="entry_long", is_maker=True), 100.0
    )
    assert fill is not None
    assert fill.fee == pytest.approx(0.02)  # maker 0.0002


def test_schedule_per_symbol() -> None:
    schedule = FeeSchedule(
        open=FeeRate(rate=0.001),
        by_symbol={"BTCUSDT": FeeSchedule(open=FeeRate(rate=0.0004))},
    )
    ledger = _ledger(schedule)
    fill = ledger.execute(
        OrderRequest(side="buy", qty=1.0, signal_price=100.0, reason="entry_long", symbol="BTCUSDT"), 100.0
    )
    assert fill is not None
    assert fill.fee == pytest.approx(0.04)  # 按品种覆盖


def test_per_order_override_beats_schedule() -> None:
    """单笔覆盖优先级高于费率表。"""
    schedule = FeeSchedule(open=FeeRate(rate=0.0004))
    ledger = _ledger(schedule)
    fill = ledger.execute(
        OrderRequest(side="buy", qty=1.0, signal_price=100.0, reason="entry_long", fee_rate_override=0.0), 100.0
    )
    assert fill is not None
    assert fill.fee == 0.0
