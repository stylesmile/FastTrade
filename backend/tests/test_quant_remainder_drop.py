"""待补成交队列满时丢弃订单必须可观测的回归测试（审计 B8）。

背景：
    ``AccountLedger.add_remainder`` 在队列超过 5 笔时丢弃最旧的订单，
    此前只写日志，页面完全看不到这一部分"少成交"。修复后：
    1. ``add_remainder`` 返回被丢弃的订单列表，供调用方汇总；
    2. ``run_tick`` 把丢弃量写入 ``unfilled[reason=remainder_dropped]``。
"""

from app.modules.quant.execution.base import AccountLedger, OrderRequest


def _order(qty: float = 1.0, side: str = "buy") -> OrderRequest:
    """构造一笔待补订单。"""
    return OrderRequest(side=side, qty=qty, signal_price=100.0, reason="entry_long", symbol="BTCUSDT")


def test_add_remainder_returns_dropped_orders() -> None:
    """队列超过 5 笔时，返回被丢弃的最旧订单，便于上层留痕。"""
    ledger = AccountLedger(10000.0)
    dropped_total: list[OrderRequest] = []
    for _ in range(7):
        dropped_total.extend(ledger.add_remainder(_order()))
    assert len(ledger.remainders) == 5
    assert len(dropped_total) == 2, "应返回被丢弃的 2 笔"


def test_add_remainder_returns_empty_when_no_drop() -> None:
    """未超上限时不返回任何丢弃订单。"""
    ledger = AccountLedger(10000.0)
    assert ledger.add_remainder(_order()) == []
