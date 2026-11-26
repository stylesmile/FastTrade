"""资金费在 run_tick 中结算的回归测试（审计 B2）。

锁定：run_tick 接受可选 funding_rate，在成交价上结算资金费并扣减账本现金；
不传时行为与历史一致（无资金费）。
"""

import asyncio
from datetime import datetime, timedelta
from types import SimpleNamespace

from app.modules.quant.execution.base import AccountLedger, OrderRequest
from app.modules.quant.execution.runner import PaperExecutor, run_tick
from app.modules.quant.strategy.api import Candle, Strategy


class Hold(Strategy):
    name = "空转"
    startup_candle_count = 0

    def on_bar(self, api, candles, index):
        return None


def _candles() -> list[Candle]:
    start = datetime(2024, 1, 1)
    return [Candle((start + timedelta(hours=i)).isoformat(), 100.0, 102.0, 98.0, 100.0, 1000) for i in range(3)]


def _patch(monkeypatch) -> None:
    monkeypatch.setattr(
        "app.modules.quant.execution.runner.load_strategy",
        lambda _n, *a, **k: SimpleNamespace(name="空转", mode="event", cls=Hold),
    )


def test_run_tick_applies_funding_rate(monkeypatch) -> None:
    """传入 funding_rate 时，持仓账本被扣减资金费。"""
    _patch(monkeypatch)
    ledger = AccountLedger(10000.0, fee_rate=0.0, slippage=0.0)
    ledger.execute(OrderRequest(side="buy", qty=10.0, signal_price=100.0), 100.0)  # 名义 1000
    cash_before = ledger.cash
    asyncio.run(
        run_tick(
            mode="paper",
            executor=PaperExecutor(ledger, fee_rate=0.0),
            ledger=ledger,
            strategy_name="空转",
            symbol="BTC/USDT",
            interval="1h",
            candles=_candles(),
            execution_price=100.0,
            funding_rate=0.0001,  # 多头应付 0.1
        )
    )
    assert ledger.total_funding == 0.1
    assert ledger.cash == cash_before - 0.1


def test_run_tick_without_funding_rate_is_unchanged(monkeypatch) -> None:
    """不传 funding_rate 时无资金费（历史行为不变）。"""
    _patch(monkeypatch)
    ledger = AccountLedger(10000.0, fee_rate=0.0, slippage=0.0)
    ledger.execute(OrderRequest(side="buy", qty=10.0, signal_price=100.0), 100.0)
    asyncio.run(
        run_tick(
            mode="paper",
            executor=PaperExecutor(ledger, fee_rate=0.0),
            ledger=ledger,
            strategy_name="空转",
            symbol="BTC/USDT",
            interval="1h",
            candles=_candles(),
            execution_price=100.0,
        )
    )
    assert ledger.total_funding == 0.0
