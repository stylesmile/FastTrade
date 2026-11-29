"""A股策略测试：三只 A-share 编号策略可被发现且能正常回测。

策略：A-share-001 均线趋势、A-share-002 RSI 均值回归、A-share-003 布林突破。
三只均为事件模式、A股 T+1 禁空口径（不走 sellshort）。
"""

from datetime import UTC, datetime, timedelta

from app.modules.quant.backtest.engine import run_backtest
from app.modules.quant.strategy.api import Candle
from app.modules.quant.strategy.loader import load_strategy


def _candles(count: int) -> list[Candle]:
    """构造带波动的确定性 K 线，保证指标有值。"""
    base = datetime(2024, 1, 1, tzinfo=UTC)
    rows = []
    for i in range(count):
        price = 100.0 + 10 * (i % 20) - 5 * (i % 7)  # 人为波动 | Synthetic oscillation
        rows.append(Candle(
            (base + timedelta(days=i)).isoformat(),
            price, price + 2, price - 2, price + 1, 1000 + i,
        ))
    return rows


def _check(name: str) -> None:
    """策略可加载且回测有结果。"""
    info = load_strategy(name)
    assert info.mode == "event", f"{name} 应为事件模式"
    assert info.cls.allow_short is False, f"{name} A股策略应禁空"
    result = run_backtest(_candles(80), info.cls, symbol="600519.SH", interval="1d", initial_cash=100000)
    assert result["trade_count"] >= 0
    assert isinstance(result["total_return"], float)


def test_ashare_001_ma_trend() -> None:
    """A-share-001 均线趋势策略。"""
    _check("A-share-001 均线趋势")


def test_ashare_002_rsi_reversion() -> None:
    """A-share-002 RSI 均值回归策略。"""
    _check("A-share-002 RSI均值回归")


def test_ashare_003_bollinger_breakout() -> None:
    """A-share-003 布林突破策略。"""
    _check("A-share-003 布林突破")
