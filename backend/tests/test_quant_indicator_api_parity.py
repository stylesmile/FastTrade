"""回测/实时 StrategyAPI 指标方法一致性测试。

三模式共用策略代码，回测 TradeAPI 与实时 StrategyAPI 必须暴露同一套指标方法，
否则同一策略在回测能跑、模拟/实盘会 AttributeError。
"""

from datetime import datetime, timedelta

from app.modules.quant.execution.api import StrategyAPI as LiveStrategyAPI
from app.modules.quant.execution.base import AccountLedger
from app.modules.quant.strategy.api import Candle
from app.modules.quant.strategy.api import TradeAPI as BacktestAPI

INDICATOR_METHODS = ("sma", "ema", "rsi", "stddev", "macd", "bollinger", "atr", "kdj")


def _candles() -> list[Candle]:
    base = datetime(2024, 1, 1)
    return [
        Candle((base + timedelta(days=i)).isoformat(), 100.0 + i, 101.0 + i, 99.0 + i, 100.5 + i, 1000)
        for i in range(40)
    ]


def test_both_apis_expose_indicators() -> None:
    """两种 API 都暴露全部指标方法。"""
    candles = _candles()
    backtest = BacktestAPI(candles, 10000.0)
    live = LiveStrategyAPI(AccountLedger(10000.0), submit=lambda _o: True, candles=candles)
    live.set_index(len(candles) - 1)
    for name in INDICATOR_METHODS:
        assert hasattr(backtest, name), f"回测 API 缺少 {name}"
        assert hasattr(live, name), f"实时 API 缺少 {name}"
        assert callable(getattr(backtest, name))
        assert callable(getattr(live, name))


def test_indicator_values_parity() -> None:
    """同一序列下，两种 API 的指标结果一致（无未来数据口径相同）。"""
    candles = _candles()
    backtest = BacktestAPI(candles, 10000.0)
    backtest.set_index(len(candles) - 1)  # 对齐下标 | Align index
    live = LiveStrategyAPI(AccountLedger(10000.0), submit=lambda _o: True, candles=candles)
    live.set_index(len(candles) - 1)
    assert backtest.sma(5) == live.sma(5)
    assert backtest.macd() == live.macd()
    assert backtest.bollinger() == live.bollinger()
