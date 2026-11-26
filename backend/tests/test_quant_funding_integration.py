"""资金费结算接入账本的回归测试（审计 B2）。

背景：
    ``settle_funding`` 此前是死代码——有数学、有单测，但账本与执行链从未调用，
    持仓过夜的模拟盘持续"免息"。本测试锁定：账本能按费率结算资金费并扣减现金，
    正费率多头付、空头收；rate=0 或空仓不改变任何状态。
"""

from app.modules.quant.execution.base import AccountLedger, OrderRequest


def test_apply_funding_charges_long_on_positive_rate() -> None:
    """正费率：多头持仓付资金费，现金减少。"""
    ledger = AccountLedger(10000.0, fee_rate=0.0, slippage=0.0)
    ledger.execute(OrderRequest(side="buy", qty=10.0, signal_price=100.0), 100.0)  # 开多 10 个，名义 1000
    cash_before = ledger.cash
    paid = ledger.apply_funding(price=100.0, rate=0.0001)  # 多头应付 1000 * 0.0001 = 0.1
    assert paid == 0.1
    assert ledger.cash == cash_before - 0.1


def test_apply_funding_credits_short_on_positive_rate() -> None:
    """正费率：空头持仓收资金费，现金增加。"""
    ledger = AccountLedger(10000.0, fee_rate=0.0, slippage=0.0)
    ledger.execute(OrderRequest(side="sellshort", qty=10.0, signal_price=100.0), 100.0)  # 开空 10 个
    cash_before = ledger.cash
    paid = ledger.apply_funding(price=100.0, rate=0.0001)  # 空头应收 0.1 → net_payment=-0.1
    assert paid == -0.1
    assert ledger.cash == cash_before + 0.1


def test_apply_funding_zero_rate_or_flat_no_change() -> None:
    """rate=0 或空仓时不改变现金。"""
    ledger = AccountLedger(10000.0, fee_rate=0.0, slippage=0.0)
    assert ledger.apply_funding(price=100.0, rate=0.0) == 0.0
    assert ledger.cash == 10000.0
    assert ledger.apply_funding(price=100.0, rate=0.001) == 0.0  # 空仓
    assert ledger.cash == 10000.0


def test_apply_funding_survives_snapshot() -> None:
    """资金费累计额随快照持久化，便于审计。"""
    ledger = AccountLedger(10000.0, fee_rate=0.0, slippage=0.0)
    ledger.execute(OrderRequest(side="buy", qty=10.0, signal_price=100.0), 100.0)
    ledger.apply_funding(price=100.0, rate=0.0001)
    snap = ledger.snapshot()
    assert snap.get("total_funding", 0.0) == 0.1
    restored = AccountLedger.from_snapshot(snap)
    assert restored.total_funding == 0.1
