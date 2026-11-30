"""黄金激进版策略（futures_101~104）发现与回测测试。

验证 4 个激进版能被策略发现器识别、能在 7 年黄金数据上跑通，
且激进版的性能特征与文档记录一致（101/102 正收益、103/104 高回撤）。
"""


import pytest

from app.config.path_conf import PROJECT_ROOT, QUANT_STRATEGY_DIR
from app.modules.quant.backtest.engine import load_candles, run_backtest
from app.modules.quant.strategy.loader import load_strategies

DATA = PROJECT_ROOT / "user_data/data/binance/futures/GC00Y_1d.csv"
AGGRESSIVE = [
    "futures_101_gold_ma_aggressive.py",
    "futures_102_gold_breakout_aggressive.py",
    "futures_103_gold_rsi_aggressive.py",
    "futures_104_gold_macd_aggressive.py",
]

pytestmark = pytest.mark.skipif(not DATA.exists(), reason="黄金历史数据未下载（先运行 quant download-gold）")


def test_four_aggressive_strategies_discovered() -> None:
    """4 个激进版应被识别为事件模式，且名称带「激进」。"""
    infos = {i.file.replace("\\", "/").split("/")[-1]: i for i in load_strategies(QUANT_STRATEGY_DIR)}
    for filename in AGGRESSIVE:
        assert filename in infos, f"未发现激进策略 {filename}"
        assert infos[filename].mode == "event", f"{filename} 应为事件模式"
        assert "激进" in infos[filename].name, f"{filename} 名称应标注激进"
        assert infos[filename].cls.stoploss > 0, f"{filename} 应声明风控"


def test_aggressive_strategies_backtest() -> None:
    """4 个激进版都应在 7 年数据上跑通并产出绩效。"""
    candles = load_candles(DATA)
    infos = {i.file.replace("\\", "/").split("/")[-1]: i for i in load_strategies(QUANT_STRATEGY_DIR)}
    results = {}
    for filename in AGGRESSIVE:
        r = run_backtest(candles, infos[filename].cls, symbol="GC00Y", interval="1d",
                         initial_cash=100000, fee_rate=0.0004, slippage=0.0002,
                         leverage=1.0, allow_short=True)
        assert r["candle_count"] == len(candles)
        assert len(r["equity_curve"]) == len(candles)
        results[filename] = r
    # 文档结论：101/102 正收益、103/104 亏损（方向过滤与波动控制的差异）
    assert results[AGGRESSIVE[0]]["total_return"] > 0, "101 双均线激进应为正收益"
    assert results[AGGRESSIVE[1]]["total_return"] > 0, "102 通道突破激进应为正收益"
    assert results[AGGRESSIVE[2]]["total_return"] < 0, "103 RSI 激进（无趋势过滤）应亏损"
    assert results[AGGRESSIVE[3]]["total_return"] < 0, "104 MACD 激进（过度仓位）应亏损"
