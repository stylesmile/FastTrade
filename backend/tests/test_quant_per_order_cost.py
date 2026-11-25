"""单笔手续费/滑点覆盖测试（对比 vnpy 的不足补齐）。

背景：FastTrade 与 vnpy 都只有账户级/引擎级标量费率，无法按单笔指定成本。
本测试锁定 `OrderRequest` 的单笔覆盖语义，以及回测路径的透传。
"""

from __future__ import annotations

import pytest

from app.modules.quant.execution.base import AccountLedger, OrderRequest


def _ledger(*, fee_rate: float = 0.001, slippage: float = 0.0) -> AccountLedger:
    return AccountLedger(initial_cash=100000.0, fee_rate=fee_rate, slippage=slippage, leverage=1.0)


def test_account_fee_rate_applies_by_default() -> None:
    ledger = _ledger(fee_rate=0.001)
    order = OrderRequest(side="buy", qty=1.0, signal_price=100.0, reason="entry_long")
    fill = ledger.execute(order, 100.0)
    assert fill is not None
    assert fill.fee == pytest.approx(0.1)  # 100 × 0.001


def test_per_order_fee_rate_overrides_account() -> None:
    """单笔费率覆盖：账户 0.001，该单走 maker 0.0002。"""
    ledger = _ledger(fee_rate=0.001)
    order = OrderRequest(side="buy", qty=1.0, signal_price=100.0, reason="entry_long", fee_rate_override=0.0002)
    fill = ledger.execute(order, 100.0)
    assert fill is not None
    assert fill.fee == pytest.approx(0.02)  # 100 × 0.0002


def test_per_order_slippage_overrides_account() -> None:
    """单笔滑点覆盖：账户 0，该单走 1%。"""
    ledger = _ledger(slippage=0.0)
    order = OrderRequest(side="buy", qty=1.0, signal_price=100.0, reason="entry_long", slippage_override=0.01)
    fill = ledger.execute(order, 100.0)
    assert fill is not None
    assert fill.price == pytest.approx(101.0), "买入应加 1% 滑点"


def test_zero_override_is_respected_not_treated_as_unset() -> None:
    """0 是合法覆盖值（如 maker 免费），不能被当作"未设置"。"""
    ledger = _ledger(fee_rate=0.001)
    order = OrderRequest(side="buy", qty=1.0, signal_price=100.0, reason="entry_long", fee_rate_override=0.0)
    fill = ledger.execute(order, 100.0)
    assert fill is not None
    assert fill.fee == 0.0


def test_negative_override_is_clamped_to_zero() -> None:
    ledger = _ledger(fee_rate=0.001)
    order = OrderRequest(side="buy", qty=1.0, signal_price=100.0, reason="entry_long", fee_rate_override=-0.5)
    fill = ledger.execute(order, 100.0)
    assert fill is not None
    assert fill.fee == 0.0


def test_backtest_order_carries_overrides_to_ledger() -> None:
    """回测路径：Order → OrderRequest 透传覆盖值并生效。"""
    from app.modules.quant.strategy.api import Candle, TradeAPI

    candle = Candle(date="2025-01-01", open=100.0, high=101.0, low=99.0, close=100.0, volume=1.0)
    candles = [candle, candle, candle]
    api = TradeAPI(candles=candles, initial_cash=100000.0, fee_rate=0.001, slippage=0.0, allow_short=True)
    api.set_index(0)
    # 下单并显式指定单笔费率
    assert api.buy(amount=1.0, fee_rate=0.0) is True
    api.set_index(1)
    api.execute_pending(1)
    assert api.trades, "应有成交"
    assert api.trades[-1].fee == 0.0, "单笔 0 费率应生效"
