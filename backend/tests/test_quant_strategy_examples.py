"""用户策略示例的自动发现与回测冒烟测试。"""

import math
from datetime import UTC, datetime, timedelta

import pytest

from app.config.path_conf import QUANT_STRATEGY_DIR
from app.modules.quant.backtest.engine import run_backtest
from app.modules.quant.strategy.api import Candle
from app.modules.quant.strategy.loader import load_strategies, load_strategy

# 新增示例策略：展示名 -> 预期运行模式
EXAMPLE_STRATEGIES = {
    "MACD零轴穿越": "event",
    "布林带均值回归": "event",
    "唐奇安通道突破": "event",
    "双均线多空双向": "event",
    "风控趋势跟随": "event",
    "信号均线多空": "signal",
}


def _candles(count: int = 180) -> list[Candle]:
    """构造涨跌交替的确定性日线，确保均线/突破类信号都能触发。"""
    start = datetime(2024, 1, 1, tzinfo=UTC)
    result: list[Candle] = []
    price = 100.0
    for index in range(count):
        # 四段行情：涨、跌、涨、跌，制造多次金叉/死叉与通道突破
        phase = index // 45
        direction = 1 if phase % 2 == 0 else -1
        price += direction * (1.2 + 0.4 * math.sin(index / 3))
        previous = result[-1].close if result else price
        result.append(
            Candle(
                date=(start + timedelta(days=index)).isoformat(),
                open=previous,
                high=max(previous, price) + 1.5,
                low=min(previous, price) - 1.5,
                close=price,
                volume=1000.0 + 300.0 * abs(math.sin(index / 5)),
            )
        )
    return result


def test_all_example_strategies_are_discovered() -> None:
    """示例策略应被自动发现，且模式与设计一致。"""
    infos = {item.name: item for item in load_strategies(QUANT_STRATEGY_DIR)}
    for name, mode in EXAMPLE_STRATEGIES.items():
        assert name in infos, f"未发现示例策略：{name}"
        assert infos[name].mode == mode, f"{name} 模式应为 {mode}，实际为 {infos[name].mode}"


@pytest.mark.parametrize("name", list(EXAMPLE_STRATEGIES))
def test_example_strategy_backtest_smoke(name: str) -> None:
    """每个示例策略都应能在回测引擎中跑通并产出完整结果。"""
    info = load_strategy(name, QUANT_STRATEGY_DIR)
    result = run_backtest(_candles(), info.cls, symbol="BTC/USDT", interval="1d", slippage=0.0005)
    assert result["candle_count"] >= 2
    assert len(result["equity_curve"]) == result["candle_count"]
    assert result["trade_count"] >= 0
    assert isinstance(result["trades"], list)


def test_macd_strategy_generates_long_entry() -> None:
    """MACD 策略在上涨段应产生开多成交。"""
    info = load_strategy("MACD零轴穿越", QUANT_STRATEGY_DIR)
    result = run_backtest(_candles(), info.cls, symbol="BTC/USDT", interval="1d")
    assert any(trade["side"] == "buy" for trade in result["trades"])


def test_long_short_strategy_can_open_short() -> None:
    """双均线多空双向策略在下跌段应产生开空成交。"""
    info = load_strategy("双均线多空双向", QUANT_STRATEGY_DIR)
    result = run_backtest(_candles(), info.cls, symbol="BTC/USDT", interval="1d")
    assert any(trade["side"] == "sellshort" for trade in result["trades"])


def test_signal_mode_strategy_can_open_short() -> None:
    """信号模式策略应被识别为 signal，并通过 -1 信号开空。"""
    info = load_strategy("信号均线多空", QUANT_STRATEGY_DIR)
    assert info.mode == "signal"
    result = run_backtest(_candles(), info.cls, symbol="BTC/USDT", interval="1d")
    assert any(trade["side"] == "sellshort" for trade in result["trades"])


def test_risk_managed_strategy_exposes_risk_contract() -> None:
    """风控示例策略应把止损/移动止损/回撤熔断透传到回测结果。"""
    info = load_strategy("风控趋势跟随", QUANT_STRATEGY_DIR)
    result = run_backtest(_candles(), info.cls, symbol="BTC/USDT", interval="1d")
    assert result["risk"]["stoploss"] == pytest.approx(0.05)
    assert result["risk"]["trailing_stop"] == pytest.approx(0.03)
    assert result["risk"]["max_drawdown"] == pytest.approx(0.15)
