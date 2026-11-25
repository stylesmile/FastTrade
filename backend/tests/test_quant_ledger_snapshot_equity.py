"""账户快照净值回归测试（F6）。

背景：`AccountLedger.snapshot()` 在 price<=0 时把 equity 置 0，而所有调用方都不传 price，
导致前端"净值/收益"列对所有实例显示 0.00 / -100%。
"""

from __future__ import annotations

from app.modules.quant.execution.base import AccountLedger


def _ledger() -> AccountLedger:
    return AccountLedger(initial_cash=10000.0, fee_rate=0.0, slippage=0.0, leverage=1.0)


def test_snapshot_without_price_falls_back_to_initial_cash() -> None:
    """无价格时净值回退本金，不应为 0。"""
    snapshot = _ledger().snapshot()
    assert snapshot["equity"] == 10000.0


def test_snapshot_with_price_uses_market_value() -> None:
    """有价格时按市价计算净值。"""
    ledger = _ledger()
    ledger.long_qty = 10.0
    ledger.long_cost = 100.0
    ledger.cash = 9000.0
    snapshot = ledger.snapshot(price=110.0)
    # 现金 9000 + 持仓 10×110 = 10100
    assert snapshot["equity"] == 10100.0


def test_executor_snapshot_accepts_price() -> None:
    """执行器 snapshot 必须能透传 price，否则净值永远算不出来。"""
    from app.modules.quant.execution.runner import PaperExecutor

    ledger = _ledger()
    ledger.long_qty = 10.0
    ledger.long_cost = 100.0
    ledger.cash = 9000.0
    executor = PaperExecutor(ledger)
    assert executor.snapshot(price=110.0)["equity"] == 10100.0
    assert executor.snapshot()["equity"] == 10000.0
