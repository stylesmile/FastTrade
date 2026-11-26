"""盘口缺失时开仓保守处理的回归测试（审计 B6）。

背景：
    ``depth=None``（断线/冷启动/薄盘口）时旧行为按"无约束"满量成交，系统性高估容量。
    新增可选 ``require_depth``：为 True 且无盘口时，开仓单留待下一 tick（不成交），
    平仓/止损仍放行以保证敞口能收敛。默认 False 保持历史口径与既有 parity 测试兼容。
"""

from app.modules.quant.execution.base import AccountLedger, OrderRequest
from app.modules.quant.execution.runner import PaperExecutor


def test_require_depth_blocks_entry_without_book() -> None:
    """require_depth=True 且无盘口时，开仓单不成交。"""
    ledger = AccountLedger(10000.0, fee_rate=0.0, slippage=0.0)
    executor = PaperExecutor(ledger, fee_rate=0.0, require_depth=True)
    order = OrderRequest(side="buy", qty=1.0, signal_price=100.0, reason="entry_long")
    import asyncio

    fill = asyncio.run(executor.execute(order, 100.0, depth=None))
    assert fill is None, "无盘口时开仓不应成交"
    assert ledger.long_qty == 0.0
    assert len(ledger.remainders) == 1, "应留待下一 tick"


def test_require_depth_allows_exit_without_book() -> None:
    """require_depth=True 时平仓/止损仍放行，避免敞口裸奔。"""
    ledger = AccountLedger(10000.0, fee_rate=0.0, slippage=0.0)
    ledger.execute(OrderRequest(side="buy", qty=2.0, signal_price=100.0), 100.0)
    executor = PaperExecutor(ledger, fee_rate=0.0, require_depth=True)
    exit_order = OrderRequest(side="sell", qty=2.0, signal_price=100.0, reason="stop_loss")
    import asyncio

    fill = asyncio.run(executor.execute(exit_order, 100.0, depth=None))
    assert fill is not None, "平仓/止损必须放行"
    assert ledger.long_qty == 0.0


def test_require_depth_default_false_keeps_legacy() -> None:
    """默认（require_depth=False）无盘口仍按旧口径成交，保持向后兼容。"""
    ledger = AccountLedger(10000.0, fee_rate=0.0, slippage=0.0)
    executor = PaperExecutor(ledger, fee_rate=0.0)
    import asyncio

    fill = asyncio.run(executor.execute(OrderRequest(side="buy", qty=1.0, signal_price=100.0), 100.0, depth=None))
    assert fill is not None, "默认行为应保持兼容"
