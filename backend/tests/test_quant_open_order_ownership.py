"""对账只撤销本系统挂单测试（M4）。

背景：对账会撤销该交易对下所有超期挂单，包括用户手动挂的保护性止损/限价单。
修复后 runner 只撤销带 "ft-" 前缀（本系统创建）的挂单。
"""

from __future__ import annotations

from app.modules.quant.execution.api import StrategyAPI
from app.modules.quant.execution.base import AccountLedger
from app.modules.quant.execution.reconcile import stale_open_orders


def _order(order_id: int, client_id: str, time_ms: int) -> dict:
    return {"orderId": order_id, "clientOrderId": client_id, "time": time_ms}


def test_stale_open_orders_returns_all_stale_regardless_of_prefix() -> None:
    """stale_open_orders 只按时间判定；前缀过滤由 runner 负责。"""
    now_ms = 10_000_000
    orders = [
        _order(1, "ft-BTCUSDT-20250101-buy-0", now_ms - 10_000_000),
        _order(2, "manual-stop", now_ms - 10_000_000),
        _order(3, "ft-BTCUSDT-20250101-sell-1", now_ms),
    ]
    stale = stale_open_orders(orders, max_age_seconds=60, now_ms=now_ms)
    stale_ids = {item["orderId"] for item in stale}
    assert stale_ids == {1, 2}, "只按时间判定超期"


def test_system_prefix_matches_generated_ids() -> None:
    """本系统生成的 clientOrderId 必须带 ft- 前缀，否则对账不会撤销它。"""
    ledger = AccountLedger(initial_cash=10000.0, fee_rate=0.0, slippage=0.0, leverage=1.0)
    api = StrategyAPI(
        ledger,
        submit=lambda order: True,
        candles=[],
        allow_short=True,
        allow_add=False,
        timestamp="2025-01-01T00:00:00+00:00",
    )
    api.symbol = "BTCUSDT"
    api.bar_ts = "2025-01-01T00:00:00+00:00"
    client_id = api._make_client_id("buy")
    assert client_id.startswith("ft-"), client_id
    assert len(client_id) <= 36
