"""风控心跳不更新移动止损极值的回归测试（审计 B4）。

背景：
    1m 风控心跳只应评估止损/熔断，不应抬高 long_peak / 压低 short_trough。
    否则 4h/1d 策略的一根 1m 插针就会把极值推到回测永远不会到的价位，
    移动止损提前触发，三模式口径不一致。
"""

from app.modules.quant.execution.base import AccountLedger, OrderRequest


def _long_ledger(price: float = 100.0) -> AccountLedger:
    """建一个多头仓位，锁定 long_peak 初值。"""
    ledger = AccountLedger(10000.0, fee_rate=0.0, slippage=0.0)
    ledger.execute(OrderRequest(side="buy", qty=10.0, signal_price=price), price)
    return ledger


def test_mark_skips_extremes_when_disabled() -> None:
    """update_extremes=False 时高低价不得改写 long_peak/short_trough。"""
    ledger = _long_ledger()
    before_peak = ledger.long_peak
    before_equity_peak = ledger.peak_equity
    ledger.mark(150.0, low=140.0, high=200.0, update_equity_peak=False, update_extremes=False)
    assert ledger.long_peak == before_peak, "心跳用 1m 插针不应抬高 long_peak"
    assert ledger.peak_equity == before_equity_peak, "update_equity_peak=False 时净值峰值也不应变化"


def test_mark_updates_extremes_by_default() -> None:
    """默认（回测/信号 tick）仍应更新极值。"""
    ledger = _long_ledger()
    ledger.mark(150.0, low=140.0, high=200.0)
    assert ledger.long_peak == 200.0
