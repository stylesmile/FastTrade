"""双向趋势网格合约策略（BTC/ETH/XAU）的发现、契约与回测测试。

参考 freqtrade 的 TrendGridProDualV2Futures，把“4h 趋势体制 + 1h 回踩/反弹入场 +
ATR 网格加仓 + 目标利润/时间止损”迁移到本项目自研 quant_api 事件模式。
杠杆固定 10 倍，XAU 以 PAXG（锚定黄金的代币）作为交易代理。
"""

import math
from datetime import UTC, datetime, timedelta

from app.config.path_conf import QUANT_STRATEGY_DIR
from app.modules.quant.backtest.engine import run_backtest
from app.modules.quant.strategy.api import Candle
from app.modules.quant.strategy.loader import load_strategies, load_strategy

STRATEGIES = {
    "BTC/USDT": "双向趋势网格BTC",
    "ETH/USDT": "双向趋势网格ETH",
    "XAU/USDT": "双向趋势网格XAU",
}


def _candles(count: int = 1500) -> list[Candle]:
    """构造上涨-下跌-上涨三段趋势，并叠加周期性回调，保证多空回踩/反弹信号都能触发。

    策略经寻优后使用 200~300 根的长期趋势确认，因此每段趋势需足够长（500 根）
    才能建立稳定的 EMA200 斜率；正弦波动制造规律性的 pullback / bounce。
    """
    start = datetime(2024, 1, 1, tzinfo=UTC)
    result: list[Candle] = []
    base = 100.0
    for i in range(count):
        phase = i // 500
        direction = 1 if phase % 2 == 0 else -1
        base = max(10.0, base * (1 + direction * 0.0018))
        # 趋势内摆动：约每 24 根完成一次回踩/反弹，幅度足以跌破短期均线
        price = base * (1 + 0.015 * math.sin(i / 4))
        prev = result[-1].close if result else price
        result.append(
            Candle(
                date=(start + timedelta(hours=i)).isoformat(),
                open=prev,
                high=max(prev, price) * (1 + 0.004),
                low=min(prev, price) * (1 - 0.004),
                close=price,
                volume=1000.0 + 200 * abs(math.sin(i / 6)),
            )
        )
    return result


def test_three_grid_trend_strategies_discovered() -> None:
    """三个品种的双向趋势网格策略都应被自动发现为事件模式。"""
    infos = {item.name: item for item in load_strategies(QUANT_STRATEGY_DIR)}
    for name in STRATEGIES.values():
        assert name in infos, f"未发现策略 {name}"
        assert infos[name].mode == "event"
        assert infos[name].timeframe == "1h"


def test_grid_trend_strategies_risk_contract() -> None:
    """必须声明完整风控契约与 10 倍杠杆、可寻优参数空间。"""
    for name in STRATEGIES.values():
        info = load_strategy(name, QUANT_STRATEGY_DIR)
        assert info.cls.stoploss > 0
        # 移动止损刻意关闭：旧的 3% 移动止损会截断利润、让目标止盈永不触发，
        # 真实数据扫描确认关闭后三品种收益全部转正（见 test_quant_grid_trend_profit.py）。
        assert info.cls.trailing_stop == 0
        assert info.cls.max_drawdown > 0
        assert info.cls.startup_candle_count >= 60
        assert info.cls.leverage == 10
        assert info.cls.allow_position_add is True
        space = getattr(info.cls, "param_space", None)
        assert isinstance(space, dict) and space


def test_grid_trend_leverage_scaled_exposure_and_risk_reward() -> None:
    """10 倍杠杆必须按杠杆缩放仓位，且盈亏比不能倒挂（目标 > 止损）。

    原实现首层用 30% 可用保证金 × 10 倍 = 3 倍账户名义，4% 价格反转即亏 12% 账户，
    两次连亏触发 15% 回撤熔断后永久停手，一年只剩个位数交易。修复要求：
    - 声明 exposure（总名义敞口上限，按账户倍数）；
    - stoploss 严格小于 target_profit，风险回报比 > 1。
    """
    for name in STRATEGIES.values():
        info = load_strategy(name, QUANT_STRATEGY_DIR)
        exposure = float(getattr(info.cls, "exposure", 0.0))
        assert 0 < exposure <= 1.0, f"{name} 应声明合理的名义敞口 exposure"
        assert info.cls.stoploss < info.cls.target_profit, f"{name} 盈亏比倒挂：止损 >= 目标利润"


def test_grid_trend_strategies_backtest_smoke() -> None:
    """三策略在回测引擎中都应跑通，并产出完整绩效字段。"""
    candles = _candles()
    for symbol, name in STRATEGIES.items():
        info = load_strategy(name, QUANT_STRATEGY_DIR)
        result = run_backtest(
            candles,
            info.cls,
            symbol=symbol.replace("/", ""),
            interval="1h",
            leverage=10.0,
            slippage=0.0005,
            allow_short=True,
        )
        assert result["candle_count"] == len(candles)
        assert len(result["equity_curve"]) == len(candles)
        assert result["leverage"] == 10.0
        assert result["risk"]["stoploss"] > 0
        assert "win_rate" in result and 0 <= result["win_rate"] <= 1


def test_grid_trend_strategies_open_both_directions() -> None:
    """三段行情中多空方向都应产生成交（合约双向能力）。

    10 倍杠杆下连续止损会触发回撤熔断，导致熊市段还没走到就被停手；
    这里关闭回撤熔断（用动态子类覆盖 max_drawdown=0）来验证策略本身的多空入场逻辑。
    """
    candles = _candles()
    for name in STRATEGIES.values():
        info = load_strategy(name, QUANT_STRATEGY_DIR)
        cls = type(f"{info.cls.__name__}NoHalt", (info.cls,), {"max_drawdown": 0.0})
        result = run_backtest(candles, cls, symbol="BTCUSDT", interval="1h", leverage=10.0, slippage=0.0005)
        sides = {trade["side"] for trade in result["trades"]}
        assert "buy" in sides, f"{name} 应有开多成交，实际 {sides}"
        assert "sellshort" in sides, f"{name} 应有开空成交，实际 {sides}"
