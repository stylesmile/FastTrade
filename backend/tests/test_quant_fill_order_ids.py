"""成交流水订单标识测试（M17）。

背景：成交流水此前没有订单标识，无法与交易所订单核对；
下单失败/未成交事件只活在 last_result JSON 里，下一 tick 即被覆盖。
"""

from __future__ import annotations

from app.modules.quant.execution.base import AccountLedger, OrderRequest


def test_fill_carries_order_identifiers() -> None:
    ledger = AccountLedger(initial_cash=10000.0, fee_rate=0.0, slippage=0.0, leverage=1.0)
    order = OrderRequest(
        side="buy",
        qty=1.0,
        signal_price=100.0,
        reason="entry_long",
        symbol="BTCUSDT",
        client_order_id="ft-BTCUSDT-20250101-buy-0",
        exchange_order_id="12345678",
    )
    fill = ledger.execute(order, 100.0)
    assert fill is not None
    assert fill.client_order_id == "ft-BTCUSDT-20250101-buy-0"
    assert fill.order_id == "12345678"


def test_fill_defaults_to_empty_identifiers() -> None:
    """未提供订单标识时保持空串，不破坏既有调用方。"""
    ledger = AccountLedger(initial_cash=10000.0, fee_rate=0.0, slippage=0.0, leverage=1.0)
    order = OrderRequest(side="buy", qty=1.0, signal_price=100.0, reason="entry_long", symbol="BTCUSDT")
    fill = ledger.execute(order, 100.0)
    assert fill is not None
    assert fill.client_order_id == ""
    assert fill.order_id == ""
