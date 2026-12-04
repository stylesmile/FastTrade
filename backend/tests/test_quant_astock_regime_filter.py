"""A股策略优化测试：弱势趋势策略加入"市场状态过滤器"。

背景：3 年回测中趋势跟随类策略（004/005/011/015/018/019）亏损 24%~35%，
主因是在下跌趋势中反复产生假突破信号。优化方案：开多前要求价格站上
长期均线（MA120），即只在上升趋势中做多，下跌趋势中空仓等待。

本测试锁定：
1. 纯函数 in_uptrend 的判定契约（无未来数据）
2. 6 只被优化策略声明 regime_period 且预热足够
3. 行为：在单调下跌行情中，优化后的策略不产生任何开仓成交
"""

import importlib.util
from datetime import UTC, datetime, timedelta

from app.config.path_conf import QUANT_STRATEGY_DIR
from app.modules.quant.backtest.engine import run_backtest
from app.modules.quant.strategy.api import Candle
from app.modules.quant.strategy.loader import load_strategy

_spec = importlib.util.spec_from_file_location(
    "_ashare_regime", QUANT_STRATEGY_DIR / "_ashare_regime.py"
)
_regime = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_regime)
in_uptrend = _regime.in_uptrend

# 被优化的 6 只弱势趋势策略（显示名保持不变）
OPTIMIZED = [
    "A-share-004 EMA金叉",
    "A-share-005 MACD金叉",
    "A-share-011 均线多头排列",
    "A-share-015 EMA_RSI过滤",
    "A-share-018 双均线ATR止损",
    "A-share-019 MACD趋势跟随",
]


def test_in_uptrend_detects_regime() -> None:
    """价格在长期均线上方为上升，下方为下降；预热不足返回 False。"""
    closes = [float(100 + i) for i in range(150)]  # 稳步上升
    assert in_uptrend(closes, 119, period=120) is True
    assert in_uptrend(closes, 118, period=120) is False  # 预热不足

    down = [float(200 - i) for i in range(150)]  # 稳步下降
    assert in_uptrend(down, 130, period=120) is False


def test_optimized_strategies_declare_regime() -> None:
    """6 只策略均声明 regime_period 与足够的预热。

    经参数扫描：多数策略用 MA250 降回撤最佳；019 MACD趋势跟随用 MA120 收益更优。
    """
    expected = {
        "A-share-004 EMA金叉": 250,
        "A-share-005 MACD金叉": 250,
        "A-share-011 均线多头排列": 250,
        "A-share-015 EMA_RSI过滤": 250,
        "A-share-018 双均线ATR止损": 250,
        "A-share-019 MACD趋势跟随": 120,
    }
    for name in OPTIMIZED:
        cls = load_strategy(name).cls
        period = expected[name]
        assert getattr(cls, "regime_period", None) == period, f"{name} 未声明 regime_period={period}"
        assert cls.startup_candle_count >= period, f"{name} 预热不足，过滤器无法生效"


def test_optimized_strategies_skip_downtrend() -> None:
    """单调下跌行情中，优化后策略不产生成交（不在熊市开多）。"""
    base = datetime(2024, 1, 1, tzinfo=UTC)
    candles = [
        Candle(
            (base + timedelta(days=i)).isoformat(),
            200.0 - i, 201.0 - i, 199.0 - i, 200.0 - i - 0.5, 1000,
        )
        for i in range(180)
    ]
    for name in OPTIMIZED:
        result = run_backtest(
            candles, load_strategy(name).cls,
            symbol="600519.SH", interval="1d", initial_cash=100000,
        )
        assert result["trade_count"] == 0, f"{name} 在下跌趋势中仍开仓：{result['trade_count']} 笔"
