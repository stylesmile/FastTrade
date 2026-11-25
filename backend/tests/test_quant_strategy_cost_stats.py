"""策略可读成本统计测试（对比 vnpy 的不足补齐）。

背景：vnpy 的策略完全读不到费率与成本；FastTrade 补齐后策略可直接评估成本侵蚀。
"""

from __future__ import annotations

import pytest

from app.modules.quant.execution.base import AccountLedger
from app.modules.quant.strategy.api import Candle, TradeAPI


def _candle(price: float = 100.0) -> Candle:
    return Candle(date="2025-01-01", open=price, high=price + 1, low=price - 1, close=price, volume=1.0)


def _api(*, fee_rate: float = 0.001, slippage: float = 0.0) -> TradeAPI:
    candles = [_candle(), _candle(), _candle()]
    return TradeAPI(
        candles=candles,
        initial_cash=100000.0,
        fee_rate=fee_rate,
        slippage=slippage,
        allow_short=True,
    )


def test_strategy_can_read_fee_rate_and_slippage() -> None:
    api = _api(fee_rate=0.0004, slippage=0.001)
    assert api.fee_rate == pytest.approx(0.0004)
    assert api.slippage == pytest.approx(0.001)


def test_total_fee_starts_at_zero() -> None:
    assert _api().total_fee == 0.0


def test_total_fee_accumulates_after_trades() -> None:
    api = _api(fee_rate=0.001)
    api.set_index(0)
    api.buy(amount=1.0)
    api.set_index(1)
    api.execute_pending(1)
    assert api.trades, "应有成交"
    assert api.total_fee > 0.0
    assert api.total_fee == pytest.approx(api.trades[-1].fee)


def test_turnover_accumulates() -> None:
    ledger = AccountLedger(initial_cash=100000.0, fee_rate=0.0, slippage=0.0, leverage=1.0)
    from app.modules.quant.execution.base import OrderRequest

    ledger.execute(OrderRequest(side="buy", qty=2.0, signal_price=100.0, reason="entry_long"), 100.0)
    assert ledger.turnover == pytest.approx(200.0)


def test_total_slippage_cost_estimate() -> None:
    """滑点成本按 成交额 × 滑点比例 估算。"""
    api = _api(fee_rate=0.0, slippage=0.01)
    api.set_index(0)
    api.buy(amount=1.0)
    api.set_index(1)
    api.execute_pending(1)
    assert api.trades, "应有成交"
    # 成交额约 100 × 1.01，滑点成本 = 成交额 × 0.01
    assert api.total_slippage_cost > 0.0


def test_fee_to_equity_ratio() -> None:
    api = _api(fee_rate=0.001)
    assert api.fee_to_equity == 0.0
    api.set_index(0)
    api.buy(amount=1.0)
    api.set_index(1)
    api.execute_pending(1)
    assert 0.0 < api.fee_to_equity < 0.01, "单笔手续费占初始资金比例应很小"
