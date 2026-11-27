"""单笔最大名义额上限测试（G7）。

背景：max_order_notional 在账户级风控里从未传入 order_notional（tick 前无法预知订单量），
导致该限额恒不生效。修复：在账本 entry_budget（三模式定仓唯一入口）层限制购买力，
使回测/模拟/实盘建仓数量都不超过单笔上限。
"""

from app.modules.quant.execution.base import AccountLedger
from app.modules.quant.strategy.trading_base import sizing_qty


def test_entry_budget_capped_by_max_order_notional() -> None:
    """配置单笔上限后，开仓预算不超过该上限。"""
    ledger = AccountLedger(100000.0, fee_rate=0.0, slippage=0.0)  # 大额资金
    ledger.max_order_notional = 1000.0  # 单笔上限 1000
    budget = ledger.entry_budget(price=100.0, side="buy")
    assert budget <= 1000.0


def test_qty_respects_cap() -> None:
    """按预算定仓出的数量对应名义额不超过上限。"""
    ledger = AccountLedger(100000.0, fee_rate=0.0, slippage=0.0)
    ledger.max_order_notional = 1000.0
    budget = ledger.entry_budget(price=100.0, side="buy")
    qty = sizing_qty(budget, 1.0, 100.0, 0.0, 0.0)
    assert qty * 100.0 <= 1000.0 + 1e-6


def test_zero_cap_keeps_full_budget() -> None:
    """上限为 0（不启用）时预算不受影响。"""
    ledger = AccountLedger(100000.0, fee_rate=0.0, slippage=0.0)
    ledger.max_order_notional = 0.0
    assert ledger.entry_budget(price=100.0, side="buy") == 100000.0
