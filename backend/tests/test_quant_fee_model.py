"""手续费模型测试（补齐 vnpy 对比发现的不足）。

覆盖：开/平/平今差异化、maker/taker 双费率、按手固定费用、按交易对覆盖、
默认值与旧行为等价。
"""

from __future__ import annotations

import pytest

from app.modules.quant.execution.fee_model import (
    FeeRate,
    FeeSchedule,
    action_from_reason,
)


def test_default_schedule_is_zero() -> None:
    """默认费率全 0，不改变既有回测结果。"""
    schedule = FeeSchedule()
    assert schedule.fee(action="open", notional=10000.0, qty=1.0) == 0.0


def test_proportional_fee_matches_legacy_formula() -> None:
    """比例费率与旧的 notional * fee_rate 完全一致。"""
    schedule = FeeSchedule(open=FeeRate(rate=0.001), close=FeeRate(rate=0.001))
    assert schedule.fee(action="open", notional=10000.0, qty=1.0) == pytest.approx(10.0)


def test_per_unit_fee_for_futures() -> None:
    """期货按手固定费用：每手 3 元，2 手 = 6 元。"""
    schedule = FeeSchedule(open=FeeRate(rate=0.0, per_unit=3.0))
    assert schedule.fee(action="open", notional=500000.0, qty=2.0) == pytest.approx(6.0)


def test_open_and_close_can_differ() -> None:
    schedule = FeeSchedule(open=FeeRate(rate=0.001), close=FeeRate(rate=0.0005))
    assert schedule.fee(action="open", notional=10000.0, qty=1.0) == pytest.approx(10.0)
    assert schedule.fee(action="close", notional=10000.0, qty=1.0) == pytest.approx(5.0)


def test_close_today_falls_back_to_close_when_absent() -> None:
    schedule = FeeSchedule(close=FeeRate(rate=0.0005), close_today=None)
    assert schedule.fee(action="close_today", notional=10000.0, qty=1.0) == pytest.approx(5.0)


def test_close_today_overrides_close() -> None:
    """平今免费是国内期货常见规则。"""
    schedule = FeeSchedule(close=FeeRate(rate=0.0005), close_today=FeeRate(rate=0.0))
    assert schedule.fee(action="close_today", notional=10000.0, qty=1.0) == 0.0
    assert schedule.fee(action="close", notional=10000.0, qty=1.0) == pytest.approx(5.0)


def test_maker_taker_dual_rate() -> None:
    """加密交易所 maker/taker 双费率（vnpy 无法表达）。"""
    schedule = FeeSchedule(open=FeeRate(rate=0.0004, maker_rate=0.0002))
    assert schedule.fee(action="open", notional=10000.0, qty=1.0, is_maker=False) == pytest.approx(4.0)
    assert schedule.fee(action="open", notional=10000.0, qty=1.0, is_maker=True) == pytest.approx(2.0)


def test_maker_falls_back_to_taker_when_unset() -> None:
    schedule = FeeSchedule(open=FeeRate(rate=0.0004))
    assert schedule.fee(action="open", notional=10000.0, qty=1.0, is_maker=True) == pytest.approx(4.0)


def test_per_symbol_override() -> None:
    """按交易对覆盖费率（vnpy 单标的回测无法表达）。"""
    schedule = FeeSchedule(
        open=FeeRate(rate=0.001),
        by_symbol={"BTCUSDT": FeeSchedule(open=FeeRate(rate=0.0004))},
    )
    assert schedule.fee(action="open", notional=10000.0, qty=1.0, symbol="BTC/USDT") == pytest.approx(4.0)
    assert schedule.fee(action="open", notional=10000.0, qty=1.0, symbol="ETHUSDT") == pytest.approx(10.0)


def test_negative_inputs_produce_zero() -> None:
    schedule = FeeSchedule(open=FeeRate(rate=0.001))
    assert schedule.fee(action="open", notional=-100.0, qty=-1.0) == 0.0


def test_action_from_reason_entry_and_exit() -> None:
    assert action_from_reason("entry_long", is_buy=True) == "open"
    assert action_from_reason("entry_short", is_buy=False) == "open"
    assert action_from_reason("exit_long", is_buy=False) == "close"
    assert action_from_reason("stop_loss", is_buy=False) == "close"
    assert action_from_reason("liquidation", is_buy=True) == "close"


def test_action_from_reason_close_today() -> None:
    assert action_from_reason("close_today", is_buy=False) == "close_today"
    assert action_from_reason("平今", is_buy=False) == "close_today"


def test_action_from_reason_unknown_defaults_to_open() -> None:
    assert action_from_reason("", is_buy=True) == "open"
    assert action_from_reason("custom", is_buy=False) == "open"
