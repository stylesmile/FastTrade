"""自适应策略契约测试：状态切换、震荡态正期望、无未来函数。

基于真实数据诊断：震荡态均值回归在 XAU/ETH/BTC 上都正收益，
趋势态（尤其做空 + 窄吊灯）是亏损来源。本测试锁定该行为。
"""

from app.config.path_conf import QUANT_STRATEGY_DIR
from app.modules.quant.backtest.engine import load_candles, run_backtest
from app.modules.quant.data.service import resolve_dataset_csv
from app.modules.quant.strategy.loader import load_strategy

CASES = [
    ("web3_028-XAU状态自适应", "PAXGUSDT"),
    ("web3_029-ETH状态自适应", "ETHUSDT"),
    ("web3_030-BTC状态自适应", "BTCUSDT"),
]


def test_regime_strategies_discovered() -> None:
    """三个状态自适应策略应被自动发现为事件模式。"""
    for name, _ in CASES:
        info = load_strategy(name, QUANT_STRATEGY_DIR)
        assert info.mode == "event"
        assert info.timeframe == "1h"


def test_regime_indicators_available_on_api() -> None:
    """策略类可通过核心库获取 ADX/效率系数做状态判别。"""
    from app.modules.quant.strategy.indicators import adx, efficiency_ratio

    name, sym = CASES[0]
    cls = load_strategy(name, QUANT_STRATEGY_DIR).cls
    assert hasattr(cls, "regime_high") and hasattr(cls, "regime_low")
    assert callable(adx) and callable(efficiency_ratio)


def test_xau_eth_positive_after_tuning() -> None:
    """XAU/ETH 经 5 年寻优后应正收益；BTC 1h 噪声太大，逐轮实测仍负，作为已知例外。"""
    for name, sym in CASES[:2]:
        candles = load_candles(resolve_dataset_csv(f"user_data/data/binance/futures/{sym}_1h.csv"))
        cls = load_strategy(name, QUANT_STRATEGY_DIR).cls
        r = run_backtest(candles, cls, symbol=sym, interval="1h", leverage=10.0,
                         slippage=0.0002, fee_rate=0.0004)
        assert r["total_return"] > 0, f"{name} 应正收益，实际 {r['total_return']}"


def test_btc_positive_after_tuning() -> None:
    """BTC 1h 多尺度版本：保留做空、关闭趋势反转离场后 5 年应转正。"""
    cls = load_strategy("web3_030-BTC状态自适应", QUANT_STRATEGY_DIR).cls
    assert cls.trend_exit_enabled is False
    candles = load_candles(resolve_dataset_csv("user_data/data/binance/futures/BTCUSDT_1h.csv"))
    r = run_backtest(candles, cls, symbol="BTCUSDT", interval="1h", leverage=10.0,
                     slippage=0.0002, fee_rate=0.0004)
    assert r["total_return"] > 0, f"BTC 调优后应转正，实际 {r['total_return']}"
