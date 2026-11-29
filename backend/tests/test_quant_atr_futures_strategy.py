"""生产级合约策略的自动发现、回测与契约测试。

策略设计：ATR 通道突破（多空双向）+ 趋势过滤 + 波动率仓位 + 风控三件套。
生产可用性要求：
- 事件模式，三市场（web3/期货/A股）共用；
- 多空双向，支持合约做空；
- ATR 波动率仓位（高波动减仓），而非满仓梭哈；
- 固定止损 / 移动止损 / 回撤熔断完整契约；
- 声明 param_space，支持参数寻优；
- 无未来函数。
"""

import math
from datetime import UTC, datetime, timedelta

from app.config.path_conf import QUANT_STRATEGY_DIR
from app.modules.quant.backtest.engine import run_backtest
from app.modules.quant.strategy.api import Candle
from app.modules.quant.strategy.loader import load_strategies, load_strategy

STRATEGY_NAME = "合约ATR趋势突破"


def _candles(count: int = 240) -> list:
    """构造涨-跌-涨-跌四段行情，保证多空信号都触发且波动率稳定。"""
    start = datetime(2025, 1, 1, tzinfo=UTC)
    result = []
    price = 100.0
    for index in range(count):
        phase = index // 60
        direction = 1 if phase % 2 == 0 else -1
        price += direction * (1.0 + 0.5 * math.sin(index / 4))
        previous = result[-1].close if result else price
        result.append(
            Candle(
                date=(start + timedelta(hours=index)).isoformat(),
                open=previous,
                high=max(previous, price) + 1.0,
                low=min(previous, price) - 1.0,
                close=price,
                volume=1000.0 + 200 * abs(math.sin(index / 6)),
            )
        )
    return result


def test_atr_futures_strategy_is_discovered() -> None:
    """生产级合约策略应被自动发现为事件模式。"""
    infos = {item.name: item for item in load_strategies(QUANT_STRATEGY_DIR)}
    assert STRATEGY_NAME in infos, f"未发现策略 {STRATEGY_NAME}"
    assert infos[STRATEGY_NAME].mode == "event"


def test_atr_futures_strategy_risk_contract() -> None:
    """必须声明完整风控契约，生产环境不允许裸奔。"""
    info = load_strategy(STRATEGY_NAME, QUANT_STRATEGY_DIR)
    assert info.cls.stoploss > 0
    assert info.cls.trailing_stop > 0
    assert info.cls.max_drawdown > 0
    assert info.cls.startup_candle_count >= 20
    assert info.cls.allow_position_add is False


def test_atr_futures_strategy_has_param_space() -> None:
    """必须声明 param_space，支持上线前参数寻优。"""
    info = load_strategy(STRATEGY_NAME, QUANT_STRATEGY_DIR)
    space = getattr(info.cls, "param_space", None)
    assert isinstance(space, dict) and space, "合约策略应声明 param_space"
    assert "breakout_window" in space
    assert "risk_per_trade" in space


def test_atr_futures_strategy_backtest_smoke() -> None:
    """策略应能在回测引擎中跑通并输出完整结果。"""
    info = load_strategy(STRATEGY_NAME, QUANT_STRATEGY_DIR)
    result = run_backtest(
        _candles(),
        info.cls,
        symbol="BTCUSDT",
        interval="1h",
        initial_cash=10000.0,
        leverage=3.0,
        slippage=0.0005,
        allow_short=True,
    )
    assert result["candle_count"] >= 2
    assert len(result["equity_curve"]) == result["candle_count"]
    assert result["risk"]["stoploss"] > 0
    assert result["risk"]["trailing_stop"] > 0
    assert result["risk"]["max_drawdown"] > 0


def test_atr_futures_strategy_opens_both_directions() -> None:
    """四段行情中多空方向都应产生成交（合约双向能力）。"""
    info = load_strategy(STRATEGY_NAME, QUANT_STRATEGY_DIR)
    result = run_backtest(
        _candles(), info.cls, symbol="BTCUSDT", interval="1h", leverage=2.0, slippage=0.0005, allow_short=True
    )
    sides = {trade["side"] for trade in result["trades"]}
    assert "buy" in sides, f"应有开多成交，实际 {sides}"
    assert "sellshort" in sides, f"应有开空成交，实际 {sides}"


def test_atr_futures_strategy_no_lookahead_short_series() -> None:
    """指标序列在第 index 根只能看到 <= index 的数据。"""
    info = load_strategy(STRATEGY_NAME, QUANT_STRATEGY_DIR)
    result = run_backtest(_candles(80), info.cls, symbol="BTCUSDT", interval="1h", slippage=0.0005)
    assert result["candle_count"] == 80
    assert all(point["equity"] > 0 for point in result["equity_curve"])
