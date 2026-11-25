"""对账失败 fail-closed 回归测试（M1）。

背景：实盘对账失败时账本仍是虚拟本金/旧余额，若继续按它下真实单会超买。
修复后 `run_strategy_tick` 会用 `entries_blocked` 降级为"只平仓不开仓"。
"""

from __future__ import annotations

from app.modules.quant.execution.base import AccountLedger
from app.modules.quant.strategy.api import Candle, TradeAPI


def _api(entries_blocked: bool) -> TradeAPI:
    candle = Candle(date="2025-01-01", open=100.0, high=101.0, low=99.0, close=100.0, volume=1.0)
    api = TradeAPI(
        candles=[candle, candle],
        initial_cash=10000.0,
        fee_rate=0.0,
        slippage=0.0,
        allow_short=True,
        allow_add=False,
    )
    api.set_index(1)  # 定位到最后一根，current_price 有效 | Point at the last bar
    api.entries_blocked = entries_blocked
    return api


def test_entries_blocked_rejects_buy() -> None:
    api = _api(entries_blocked=True)
    assert api.buy(ratio=0.5) is False
    assert not api._pending, "禁止开仓时不应产生挂单"


def test_entries_blocked_rejects_sellshort() -> None:
    api = _api(entries_blocked=True)
    assert api.sellshort(ratio=0.5) is False
    assert not api._pending


def test_entries_allowed_by_default() -> None:
    api = _api(entries_blocked=False)
    assert api.buy(ratio=0.5) is True
    assert api._pending, "未禁止时应正常产生挂单"


def test_exits_still_allowed_when_entries_blocked() -> None:
    """禁止开仓不能影响平仓：持仓时 sell 必须放行。"""
    api = _api(entries_blocked=True)
    api.ledger.long_qty = 1.0
    api.ledger.long_cost = 100.0
    assert api.sell() is True, "平仓必须放行，否则敞口无法收敛"
