"""M17：TickResult.error 必须汇总本轮订单执行失败，不再恒为空。

背景：run_tick 的订单执行 except 只写 api.log()，TickResult.error 字段从未赋值，
service.py 又用 obj.last_error = result.error 覆盖旧错误，导致任何本轮执行失败
（下单被拒/网络异常）在页面上完全不可见，且历史错误被静默清空。

本测试锁定：执行器抛错时 tick.error 汇总原因，成功时为空。
"""

import asyncio
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest

from app.core.exceptions import CustomException
from app.modules.quant.execution.base import AccountLedger
from app.modules.quant.execution.runner import run_tick
from app.modules.quant.strategy.api import Strategy


def _candles() -> list:
    """两根已收盘 K 线。"""
    base = datetime.now(UTC) - timedelta(hours=5)
    out = []
    for i in range(2):
        out.append(SimpleNamespace(
            date=(base + timedelta(hours=i)).isoformat(),
            open=100.0, high=101.0, low=99.0, close=100.0, volume=100.0,
        ))
    return out


class BuyOnce(Strategy):
    """在信号根买入一次。"""

    name = "BuyOnceErrorTest"

    def on_bar(self, api, candles, index):
        if index == len(candles) - 1:
            api.buy()


class FailingExecutor:
    """下单必然失败的执行器（模拟交易所拒绝）。"""

    async def execute(self, order, price, depth=None, depth_levels=None):
        raise CustomException(msg="交易所拒单：余额不足")

    def snapshot(self, *, price=0.0):
        return {}


def _patch(monkeypatch, cls):
    monkeypatch.setattr(
        "app.modules.quant.execution.runner.load_strategy",
        lambda _name, *a, **k: SimpleNamespace(name=cls.name, mode="event", cls=cls),
    )


def test_tick_error_collects_execution_failure(monkeypatch: pytest.MonkeyPatch) -> None:
    """执行失败必须进入 tick.error，供页面展示。"""
    _patch(monkeypatch, BuyOnce)
    ledger = AccountLedger(10_000.0, fee_rate=0.001)
    tick = asyncio.run(run_tick(
        mode="paper", executor=FailingExecutor(), ledger=ledger,
        strategy_name=BuyOnce.name, symbol="BTC/USDT", interval="1h",
        candles=_candles(), execution_price=100.0,
    ))
    assert tick.error is not None, "执行失败应写入 tick.error"
    assert "余额不足" in tick.error


def test_tick_error_is_none_on_success(monkeypatch: pytest.MonkeyPatch) -> None:
    """成功 tick 的 error 保持 None。"""
    from app.modules.quant.execution.runner import PaperExecutor

    _patch(monkeypatch, BuyOnce)
    ledger = AccountLedger(10_000.0, fee_rate=0.001)
    tick = asyncio.run(run_tick(
        mode="paper", executor=PaperExecutor(ledger, fee_rate=0.001), ledger=ledger,
        strategy_name=BuyOnce.name, symbol="BTC/USDT", interval="1h",
        candles=_candles(), execution_price=100.0,
    ))
    assert tick.error is None
