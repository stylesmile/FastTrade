"""实盘 StrategyAPI 的 entries_blocked 门控测试（G1）。

背景：runner 在对账失败时设 api.entries_blocked=True，但 execution/api.py 的
StrategyAPI 从未读取该属性，导致实盘仍按虚拟本金下真实单（M1 声称修复但未生效）。
本测试锁定：blocked 时开仓被拒、平仓/止损仍放行。
"""

from app.modules.quant.execution.api import StrategyAPI
from app.modules.quant.execution.base import AccountLedger, OrderRequest


def _api(blocked: bool, with_position: bool = False):
    """构造带/不带持仓、可设 blocked 的实时接口。"""
    ledger = AccountLedger(10000.0, fee_rate=0.0, slippage=0.0)
    if with_position:
        ledger.execute(OrderRequest(side="buy", qty=1.0, signal_price=100.0), 100.0)
    orders: list[OrderRequest] = []
    api = StrategyAPI(ledger, submit=lambda o: orders.append(o) or True, bar_ts="test")
    api.entries_blocked = blocked  # runner 注入 | Runner injects
    api.set_live_price(100.0)
    return api, orders


def test_blocked_rejects_entry() -> None:
    """blocked 时开仓被拒（真实实盘不再按错误资金下单）。"""
    api, orders = _api(blocked=True)
    assert api.buy(reason="entry") is False
    assert not orders, "开仓单不得提交"


def test_blocked_allows_exit() -> None:
    """blocked 时平仓/止损仍放行，让敞口能收敛。"""
    api, orders = _api(blocked=True, with_position=True)
    assert api.sell(reason="stop_loss") is True
    assert orders and orders[0].side == "sell"


def test_unblocked_allows_entry() -> None:
    """未 blocked 时开仓正常（兼容既有行为）。"""
    api, orders = _api(blocked=False)
    assert api.buy(reason="entry") is True
    assert orders
