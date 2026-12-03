"""黄金期货 4 策略在 7 年数据上的回测冒烟测试。

数据：user_data/data/binance/futures/GC00Y_1d.csv（COMEX 黄金主连日线，约 7 年）。
验证 4 个 feature_00N 策略都能跑通、产出完整绩效，且风控契约生效。
"""

from pathlib import Path

import pytest

from app.modules.quant.backtest.engine import load_candles, run_backtest

DATA = Path(__file__).resolve().parents[1].parent / "user_data/data/binance/futures/GC00Y_1d.csv"
pytestmark = pytest.mark.skipif(not DATA.exists(), reason="黄金历史数据未下载（先运行下载器生成 GC00Y_1d.csv）")
STRATEGIES = [
    "feature_001_gold_ma_trend.py",
    "feature_002_gold_breakout.py",
    "feature_003_gold_rsi_reversion.py",
    "feature_004_gold_atr_stop.py",
]


def test_gold_data_span() -> None:
    """7 年数据应存在且跨度足够。"""
    assert DATA.exists(), f"缺少黄金数据文件：{DATA}"
    candles = load_candles(DATA)
    assert len(candles) > 1500, f"黄金数据不足 7 年量级：{len(candles)} 根"
    assert candles[0].date[:4] <= "2020", f"数据起点过晚：{candles[0].date}"


def test_four_gold_strategies_backtest() -> None:
    """4 个黄金策略都应跑通并产出完整绩效字段。"""
    from app.config.path_conf import QUANT_STRATEGY_DIR
    from app.modules.quant.strategy.loader import load_strategies

    candles = load_candles(DATA)
    infos = {i.file.replace("\\", "/").split("/")[-1]: i for i in load_strategies(QUANT_STRATEGY_DIR)}
    for filename in STRATEGIES:
        info = infos[filename]
        result = run_backtest(
            candles, info.cls, symbol="GC00Y", interval="1d",
            initial_cash=100000, fee_rate=0.0004, slippage=0.0002,
            leverage=1.0, allow_short=True,
        )
        assert result["candle_count"] == len(candles), f"{filename} K 线数不符"
        assert len(result["equity_curve"]) == len(candles), f"{filename} 净值曲线不完整"
        for key in ("total_return", "max_drawdown", "win_rate", "sharpe", "trade_count"):
            assert key in result, f"{filename} 缺少绩效字段 {key}"
        assert result["risk"]["stoploss"] > 0, f"{filename} 未声明固定止损"
