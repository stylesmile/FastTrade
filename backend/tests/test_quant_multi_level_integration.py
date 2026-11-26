"""多档盘口撮合接入执行链的回归测试（审计 B1）。

背景：
    ``walk_book_fill`` 此前是死代码——有定义、有单测，但生产撮合（PaperExecutor）
    从未调用，仍按 L1 单一价成交。本测试锁定：当执行器获得多档盘口数据时，
    大单逐档吃单、成交均价变差，且差额仍进入 unfilled。
"""

import asyncio

from app.modules.quant.execution.base import AccountLedger, OrderRequest
from app.modules.quant.execution.runner import PaperExecutor, _cap_by_depth


def test_paper_executor_accepts_depth_levels() -> None:
    """PaperExecutor.execute 支持可选 depth_levels，用多档加权均价成交。"""
    ledger = AccountLedger(10000.0, fee_rate=0.0, slippage=0.0)
    executor = PaperExecutor(ledger, fee_rate=0.0)
    order = OrderRequest(side="buy", qty=3.0, signal_price=100.0, reason="entry_long", symbol="BTCUSDT")
    # 买入吃卖档：卖一 100×1 + 卖二 101×2 → 均价 (100+202)/3 = 100.6667
    asks = [(100.0, 1.0), (101.0, 2.0)]  # 卖一 100×1、卖二 101×2
    fill = asyncio.run(executor.execute(order, 100.0, depth=(100.0, 100.0), depth_levels=([], asks)))
    assert fill is not None
    assert fill.qty == 3.0
    # 买入逐档：100×1 + 101×2 → (100 + 202)/3 = 100.6667，而非单一 100
    assert fill.price == (100.0 * 1 + 101.0 * 2) / 3


def test_cap_by_depth_ignores_levels_when_absent() -> None:
    """未提供多档数据时，行为与旧版完全一致（向后兼容）。"""
    order = OrderRequest(side="buy", qty=5.0, signal_price=100.0)
    assert _cap_by_depth(order, (10.0, 3.0)) == 3.0
    assert _cap_by_depth(order, None) == 5.0
