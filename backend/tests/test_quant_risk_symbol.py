"""风控单必须携带交易对（S1 回归测试）。

背景：`AccountLedger.risk_orders()` 此前构造的 `OrderRequest` 未填 `symbol`，
实盘真实下单时会以空 symbol 调交易所接口被拒，且异常被上层吞成 warning，
导致止损/熔断/强平静默失效。本测试锁定"风控单 symbol 非空"这一契约。
"""

from __future__ import annotations

from app.modules.quant.execution.base import AccountLedger, OrderSide
from app.modules.quant.execution.risk import RiskSettings


def _ledger_with_long(stoploss: float = 0.05) -> AccountLedger:
    """构造一个持有多头且已设置止损的账本。"""
    ledger = AccountLedger(
        initial_cash=10000.0,
        fee_rate=0.0,
        slippage=0.0,
        risk=RiskSettings(stoploss=stoploss),
        leverage=1.0,
    )
    # 以 100 开多 10 个单位
    ledger.long_qty = 10.0
    ledger.long_cost = 100.0
    ledger.cash -= 1000.0
    ledger.long_peak = 100.0
    return ledger


def test_stop_loss_order_carries_symbol() -> None:
    ledger = _ledger_with_long()
    orders = ledger.risk_orders(90.0, low=90.0, high=100.0, stop_fill_at_market=True, symbol="BTCUSDT")
    assert orders, "价格跌破止损应产生风控单"
    for order, _fill in orders:
        assert order.symbol == "BTCUSDT", f"风控单缺少 symbol: {order}"
        assert order.reason == "stop_loss"


def test_drawdown_breaker_order_carries_symbol() -> None:
    ledger = AccountLedger(
        initial_cash=10000.0,
        fee_rate=0.0,
        slippage=0.0,
        risk=RiskSettings(max_drawdown=0.1),
        leverage=1.0,
    )
    # 持仓成本 100、数量 100（名义 10000），价格跌到 80 时净值约 8000，回撤 20% > 10%
    ledger.long_qty = 100.0
    ledger.long_cost = 100.0
    ledger.cash = 0.0
    ledger.long_peak = 100.0
    ledger.peak_equity = 10000.0

    orders = ledger.risk_orders(80.0, low=80.0, high=100.0, stop_fill_at_market=True, symbol="ETHUSDT")
    assert orders, "回撤熔断应产生风控单"
    for order, _fill in orders:
        assert order.symbol == "ETHUSDT"
        assert order.reason == "max_drawdown"


def test_liquidation_order_carries_symbol() -> None:
    ledger = AccountLedger(
        initial_cash=1000.0,
        fee_rate=0.0,
        slippage=0.0,
        risk=RiskSettings(),
        leverage=10.0,
    )
    ledger.long_qty = 10.0
    ledger.long_cost = 100.0
    ledger.cash = 100.0

    orders = ledger.risk_orders(50.0, low=50.0, high=100.0, stop_fill_at_market=True, symbol="BTCUSDT")
    assert orders, "净值跌破维持保证金应强平"
    for order, _fill in orders:
        assert order.symbol == "BTCUSDT"
        assert order.reason == "liquidation"


def test_symbol_defaults_to_empty_for_backtest_compat() -> None:
    """回测路径不传 symbol，仍应正常工作（向后兼容）。"""
    ledger = _ledger_with_long()
    orders = ledger.risk_orders(90.0, low=90.0, high=100.0)
    assert orders, "回测路径也应产生风控单"
    assert all(order.symbol == "" for order, _ in orders), "回测不传 symbol 时保持空串"
