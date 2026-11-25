"""实盘下单保护测试（审计 M12 价格偏离 / M13 深度缺失）。

背景：
- M13：盘口缺失时 `_cap_by_depth` 返回原量（无约束），实盘会扫穿多档；
- M12：WS 断流后解析价可能远离真实盘口，按该价下市价单会明显偏离。

两者都应让**开仓单** fail-closed，但**平仓/止损单**必须放行（收敛敞口优先）。
"""

from __future__ import annotations

import asyncio

import pytest

from app.core.exceptions import CustomException
from app.modules.quant.execution.base import AccountLedger, OrderRequest
from app.modules.quant.execution.runner import LiveExecutor


class _StubClient:
    """最小下单客户端替身：记录被调用次数。"""

    def __init__(self) -> None:
        self.placed = 0

    def normalize_qty(self, symbol: str, qty: float, market: bool = True) -> float:
        return qty

    def check_order(self, symbol: str, qty: float, price: float, *, skip_min_notional: bool = False):
        return True, ""

    def symbol_info(self, symbol: str):
        return {"base_asset": "BTC", "quote_asset": "USDT"}

    def place_market_order_verified(self, symbol, side, qty, *, client_order_id="", **_kw):
        self.placed += 1
        return {"status": "FILLED", "executedQty": str(qty), "cummulativeQuoteQty": "100", "fills": []}


def _executor(*, dry_run: bool = False, max_price_deviation: float = 0.0) -> LiveExecutor:
    ledger = AccountLedger(initial_cash=10000.0, fee_rate=0.0, slippage=0.0, leverage=1.0)
    ex = LiveExecutor(ledger, api_key="k", api_secret="s", dry_run=dry_run, max_price_deviation=max_price_deviation)
    ex._client = _StubClient()
    return ex


def _order(side: str = "buy", reason: str = "entry_long", qty: float = 1.0, price: float = 100.0) -> OrderRequest:
    return OrderRequest(side=side, qty=qty, signal_price=price, reason=reason, symbol="BTCUSDT")


def test_entry_rejected_when_depth_missing() -> None:
    """M13：无盘口时开仓单必须被拒绝。"""
    ex = _executor()
    with pytest.raises(CustomException, match="盘口深度不可用"):
        asyncio.run(ex.execute(_order(), 100.0, None))


def test_exit_allowed_when_depth_missing() -> None:
    """M13：无盘口时平仓单必须放行，否则敞口无法收敛。"""
    ex = _executor()
    ex.ledger.long_qty = 1.0
    ex.ledger.long_cost = 100.0
    result = asyncio.run(ex.execute(_order(side="sell", reason="stop_loss"), 100.0, None))
    assert result is not None, "平仓单应成交"


def test_entry_rejected_on_excessive_price_deviation() -> None:
    """M12：现价相对信号价偏离超阈值时拒绝开仓。"""
    ex = _executor(max_price_deviation=0.01)  # 1%
    with pytest.raises(CustomException, match="成交价偏离信号价"):
        asyncio.run(ex.execute(_order(price=100.0), 105.0, (1e9, 1e9)))


def test_entry_allowed_within_deviation() -> None:
    ex = _executor(max_price_deviation=0.05)  # 5%
    result = asyncio.run(ex.execute(_order(price=100.0), 102.0, (1e9, 1e9)))
    assert result is not None


def test_deviation_guard_disabled_by_default() -> None:
    """阈值为 0 时不启用保护，保持既有行为。"""
    ex = _executor(max_price_deviation=0.0)
    result = asyncio.run(ex.execute(_order(price=100.0), 200.0, (1e9, 1e9)))
    assert result is not None


def test_exit_bypasses_deviation_guard() -> None:
    """M12：平仓单不受偏离保护限制。"""
    ex = _executor(max_price_deviation=0.01)
    ex.ledger.long_qty = 1.0
    ex.ledger.long_cost = 100.0
    result = asyncio.run(ex.execute(_order(side="sell", reason="stop_loss", price=100.0), 150.0, (1e9, 1e9)))
    assert result is not None
