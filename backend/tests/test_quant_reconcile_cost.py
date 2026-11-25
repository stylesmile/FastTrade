"""对账成本校正测试（M3）。

背景：`reconcile` 只在 `long_cost<=0` 时兜底，已有持仓时成本不更新，
导致已实现盈亏与后续止损价长期失真。
"""

from __future__ import annotations

from app.modules.quant.execution.base import AccountLedger
from app.modules.quant.execution.reconcile import replay_trades


def test_replay_trades_returns_avg_cost() -> None:
    trades = [
        {"isBuyer": True, "price": "100", "qty": "1", "commission": "0.1", "commissionAsset": "USDT"},
        {"isBuyer": True, "price": "110", "qty": "1", "commission": "0.1", "commissionAsset": "USDT"},
    ]
    result = replay_trades(trades, quote_asset="USDT")
    # 加权均价 (100+110)/2 = 105
    assert result["avg_cost"] == 105.0
    assert result["long_qty"] == 2.0


def test_reconcile_overwrites_cost_when_provided() -> None:
    ledger = AccountLedger(initial_cash=10000.0, fee_rate=0.0, slippage=0.0, leverage=1.0)
    ledger.long_qty = 2.0
    ledger.long_cost = 999.0  # 错误的成本 | Wrong cost
    ledger.reconcile(long_qty=2.0, long_cost=105.0, price=110.0)
    assert ledger.long_cost == 105.0, "有可信复算成本时应覆盖"


def test_reconcile_keeps_existing_cost_when_not_provided() -> None:
    ledger = AccountLedger(initial_cash=10000.0, fee_rate=0.0, slippage=0.0, leverage=1.0)
    ledger.long_qty = 2.0
    ledger.long_cost = 105.0
    ledger.reconcile(long_qty=2.0, price=110.0)
    assert ledger.long_cost == 105.0, "未提供复算成本时不应改动"


def test_reconcile_falls_back_to_price_when_cost_unknown() -> None:
    ledger = AccountLedger(initial_cash=10000.0, fee_rate=0.0, slippage=0.0, leverage=1.0)
    ledger.long_qty = 2.0
    ledger.long_cost = 0.0
    ledger.reconcile(long_qty=2.0, price=110.0)
    assert ledger.long_cost == 110.0, "成本未知时用最新价兜底"
