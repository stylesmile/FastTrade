"""回测资金费按8h时点结算，与实盘对齐。

背景：回测此前只要 funding_rate 非0就每根K线结算，实盘按8h墙钟判定。
本测试锁定新增 funding_interval_hours 参数：0=旧行为（每根），>0=按K线时间戳
距上次结算满 N 小时才结算（与实盘 funding_settlement_due 同语义）。
"""

from datetime import UTC, datetime, timedelta

from app.modules.quant.backtest.engine import run_backtest
from app.modules.quant.strategy.api import Strategy


class AlwaysLong(Strategy):
    """首根满仓做多并一直持有，便于观察资金费扣减。"""

    name = "AlwaysLongFunding"
    timeframe = "1h"
    startup_candle_count = 0

    def on_bar(self, api, candles, index):
        if index == 0 and api.long_qty <= 0:
            api.buy(ratio=0.95, reason="open")


def _candles(count: int) -> list:
    """从 2024-01-01 00:00 UTC 起，每小时一根。"""
    from app.modules.quant.strategy.api import Candle

    base = datetime(2024, 1, 1, tzinfo=UTC)
    return [
        Candle(
            (base + timedelta(hours=i)).isoformat(),
            100.0, 101.0, 99.0, 100.0, 1000,
        )
        for i in range(count)
    ]


def _funding(rate: float, interval_hours: float) -> float:
    """运行一次回测，返回资金费绝对值。"""
    result = run_backtest(
        _candles(24), AlwaysLong, symbol="BTC/USDT", interval="1h",
        initial_cash=100000, fee_rate=0.0, slippage=0.0,
        funding_rate=rate, funding_interval_hours=interval_hours,
    )
    return abs(result["total_funding"])


def test_legacy_per_bar_charges_every_bar() -> None:
    """funding_interval_hours=0 保持旧行为：每根结算（费用最大）。"""
    legacy = _funding(0.0001, 0.0)
    assert legacy > 0, "旧行为应产生资金费"


def test_eight_hour_schedule_reduces_funding() -> None:
    """8h 周期：24 根1h K线约结算 3 次，费用显著低于每根结算（约 1/8）。"""
    legacy = _funding(0.0001, 0.0)
    scheduled = _funding(0.0001, 8.0)
    assert 0 < scheduled < legacy, f"8h 周期应减少资金费：legacy={legacy} scheduled={scheduled}"
    # 24 根每8h一次 ≈ 3 次，应约为每根结算的 1/8（容差放宽）
    assert abs(scheduled / legacy - 3 / 24) < 0.12, f"比例异常：{scheduled/legacy}"

    result = run_backtest(
        _candles(24), AlwaysLong, symbol="BTC/USDT", interval="1h",
        initial_cash=100000, fee_rate=0.0, slippage=0.0,
        funding_rate=0.0001, funding_interval_hours=8.0,
    )
    assert result["funding_interval_hours"] == 8.0


def test_no_funding_when_rate_zero() -> None:
    """rate=0 完全无资金费。"""
    result = run_backtest(
        _candles(24), AlwaysLong, symbol="BTC/USDT", interval="1h",
        initial_cash=100000, fee_rate=0.0, slippage=0.0,
        funding_rate=0.0, funding_interval_hours=8.0,
    )
    assert result["total_funding"] == 0.0
