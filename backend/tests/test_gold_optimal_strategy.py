"""黄金最优可达策略（feature_201）契约测试。

背景：目标月化 10% 在 7 年黄金日线 + 真实成本下不可达（实测最优约 1%/月）。
本测试锁定经训练/验证切分验证过的最优稳健变体：102 调参（w=10, ratio=1.0）。
"""

import pytest

from app.config.path_conf import PROJECT_ROOT, QUANT_STRATEGY_DIR
from app.modules.quant.backtest.engine import load_candles, run_backtest
from app.modules.quant.strategy.loader import load_strategies

DATA = PROJECT_ROOT / "user_data/data/binance/futures/GC00Y_1d.csv"
FILE = "feature_201_gold_optimal.py"

pytestmark = pytest.mark.skipif(not DATA.exists(), reason="黄金历史数据未下载（先运行 quant download-gold）")


def _monthly(total_return: float, months: int) -> float:
    """总收益换算月化复合收益。"""
    return (1 + total_return) ** (1 / months) - 1 if total_return > -1 else -1.0


def test_optimal_strategy_discovered() -> None:
    """feature_201 应被识别为事件模式并声明风控与寻优空间。"""
    infos = {i.file.replace("\\", "/").split("/")[-1]: i for i in load_strategies(QUANT_STRATEGY_DIR)}
    assert FILE in infos, f"未发现 {FILE}"
    info = infos[FILE]
    assert info.mode == "event"
    assert info.cls.stoploss > 0 and info.cls.max_drawdown > 0
    assert info.cls.window == 10 and info.cls.ratio == 1.0
    assert isinstance(getattr(info.cls, "param_space", None), dict)


def test_optimal_strategy_performance_and_robustness() -> None:
    """全样本月化 >= 0.9%，且训练/验证切分两段均为正（非过拟合）。"""
    candles = load_candles(DATA)
    infos = {i.file.replace("\\", "/").split("/")[-1]: i for i in load_strategies(QUANT_STRATEGY_DIR)}
    cls = infos[FILE].cls
    split = int(len(candles) * 0.7)

    def run(data):
        return run_backtest(data, cls, symbol="GC00Y", interval="1d", initial_cash=100000,
                            fee_rate=0.0004, slippage=0.0002, leverage=1.0, allow_short=True)

    full = run(candles)
    train = run(candles[:split])
    test = run(candles[split:])
    assert _monthly(full["total_return"], 84) >= 0.009, "全样本月化应约 1%"
    assert train["total_return"] > 0, "训练段应为正"
    assert test["total_return"] > 0, "验证段应为正（非过拟合）"
    assert full["max_drawdown"] < 0.30, f"回撤过高：{full['max_drawdown']}"
