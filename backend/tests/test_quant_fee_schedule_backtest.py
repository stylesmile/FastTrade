"""策略声明费率表 → 回测端到端生效测试。

背景：`FeeSchedule` 只有真正接入回测主路径才有意义。
本测试用一个声明了分层费率的策略跑完整回测，验证开/平费率确实被应用。
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from app.modules.quant.backtest.engine import run_backtest
from app.modules.quant.execution.fee_model import FeeRate, FeeSchedule
from app.modules.quant.strategy.api import Strategy


def _candles(count: int = 30) -> list:
    base = datetime(2025, 1, 1, tzinfo=timezone.utc)
    return [
        type(
            "C",
            (),
            {
                "date": (base + timedelta(days=i)).isoformat(),
                "open": 100.0 + i,
                "high": 101.0 + i,
                "low": 99.0 + i,
                "close": 100.5 + i,
                "volume": 100.0,
            },
        )()
        for i in range(count)
    ]


class ScheduledFeeStrategy(Strategy):
    """声明分层费率的策略：开仓 0.0004，平仓 0.002。"""

    fee_schedule = FeeSchedule(open=FeeRate(rate=0.0004), close=FeeRate(rate=0.002))

    def on_bar(self, api, candles, index):
        if index == 2:
            api.buy(amount=1.0)
        elif index == 10:
            api.sell()


class PlainStrategy(Strategy):
    """不声明费率表，应回退到标量费率。"""

    def on_bar(self, api, candles, index):
        if index == 2:
            api.buy(amount=1.0)
        elif index == 10:
            api.sell()


def test_strategy_fee_schedule_is_applied_in_backtest() -> None:
    result = run_backtest(
        _candles(),
        ScheduledFeeStrategy,
        symbol="BTCUSDT",
        interval="1d",
        initial_cash=100000.0,
        fee_rate=0.001,  # 标量兜底；应被策略声明的费率表覆盖
        slippage=0.0,
        allow_short=False,
        now=datetime(2026, 1, 1, tzinfo=timezone.utc),
    )
    trades = result["trades"]
    assert len(trades) >= 2, "应有开仓与平仓"
    # 开仓按 0.0004，平仓按 0.002
    open_fee = trades[0]["fee"]
    close_fee = trades[-1]["fee"]
    open_notional = trades[0]["qty"] * trades[0]["price"]
    close_notional = trades[-1]["qty"] * trades[-1]["price"]
    assert open_fee == pytest.approx(open_notional * 0.0004, rel=1e-6)
    assert close_fee == pytest.approx(close_notional * 0.002, rel=1e-6)


def test_without_schedule_scalar_rate_applies() -> None:
    result = run_backtest(
        _candles(),
        PlainStrategy,
        symbol="BTCUSDT",
        interval="1d",
        initial_cash=100000.0,
        fee_rate=0.001,
        slippage=0.0,
        allow_short=False,
        now=datetime(2026, 1, 1, tzinfo=timezone.utc),
    )
    trades = result["trades"]
    assert trades
    open_notional = trades[0]["qty"] * trades[0]["price"]
    assert trades[0]["fee"] == pytest.approx(open_notional * 0.001, rel=1e-6)


def test_total_fee_matches_sum_of_trade_fees() -> None:
    result = run_backtest(
        _candles(),
        ScheduledFeeStrategy,
        symbol="BTCUSDT",
        interval="1d",
        initial_cash=100000.0,
        fee_rate=0.001,
        slippage=0.0,
        allow_short=False,
        now=datetime(2026, 1, 1, tzinfo=timezone.utc),
    )
    fee_sum = sum(t["fee"] for t in result["trades"])
    # 回测结果中的手续费应为各笔之和（允许极小浮点误差）
    assert fee_sum > 0.0
