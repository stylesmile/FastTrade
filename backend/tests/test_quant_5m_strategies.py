"""5 分钟专用策略契约测试：只做多趋势翻转 + 周期按小时换算。

背景（docs/quant/30、31）：
- 把 1h 自适应策略直接搬到 5m 全亏（均值回归在 5m 无效、成本放大 12 倍）；
- 5m 上真正有效的是「EMA 交叉翻转 + 只做多」：XAU 夏普 1.02、BTC +11.4%；
- 做空在 5m 上严重拖累（XAU 关做空夏普 0.92→1.02，ETH 从 -22.5% 转正）。
"""

from app.config.path_conf import QUANT_STRATEGY_DIR
from app.modules.quant.backtest.engine import load_candles, run_backtest
from app.modules.quant.data.service import resolve_dataset_csv
from app.modules.quant.strategy.loader import load_strategy

CASES = [
    ("web3_031-XAU5m趋势", "PAXGUSDT"),
    ("web3_032-ETH5m趋势", "ETHUSDT"),
    ("web3_033-BTC5m趋势", "BTCUSDT"),
]


def test_three_5m_strategies_discovered() -> None:
    """三个 5m 策略应被自动发现，且声明 5m 周期。"""
    for name, _ in CASES:
        info = load_strategy(name, QUANT_STRATEGY_DIR)
        assert info.mode == "event", f"{name} 应为事件模式"
        assert info.timeframe == "5m", f"{name} 周期应为 5m"


def test_periods_declared_in_hours() -> None:
    """均线周期必须按小时声明，运行时按 bars_per_hour 换算，避免 5m 语义错位。"""
    for name, _ in CASES:
        cls = load_strategy(name, QUANT_STRATEGY_DIR).cls
        assert cls.trend_timeframe == "1h"
        assert cls.bars_per_hour == 12
        assert cls.ema_fast_h < cls.ema_slow_h
        assert cls.ema_slow_h >= 72, f"{name} 慢线过短，5m 上易被噪声主导"


def test_long_only() -> None:
    """5m 做空实测为净拖累，三个策略都必须只做多。"""
    for name, _ in CASES:
        cls = load_strategy(name, QUANT_STRATEGY_DIR).cls
        assert cls.allow_short is False, f"{name} 应只做多"


def test_cost_gate_present() -> None:
    """必须有成本闸门参数，否则 5m 高频交易被手续费吃掉。"""
    for name, _ in CASES:
        cls = load_strategy(name, QUANT_STRATEGY_DIR).cls
        assert cls.min_edge_mult > 0
        assert cls.min_bars_between_trades > 0


def test_trade_frequency_is_low() -> None:
    """5 年内交易笔数应显著低于 1h 直接搬运时的 1200+ 笔。"""
    name, sym = CASES[2]
    candles = load_candles(resolve_dataset_csv(f"user_data/data/binance/futures/{sym}_5m.csv"))
    cls = load_strategy(name, QUANT_STRATEGY_DIR).cls
    r = run_backtest(candles, cls, symbol=sym, interval="5m", leverage=10.0,
                     slippage=0.0002, fee_rate=0.0004)
    assert r["closed_trade_count"] < 600, f"5m 交易过频：{r['closed_trade_count']} 笔"


def test_5m_all_three_positive() -> None:
    """三个 5m 策略在各自品种上都应取得正收益。"""
    for name, sym in CASES:
        candles = load_candles(resolve_dataset_csv(f"user_data/data/binance/futures/{sym}_5m.csv"))
        cls = load_strategy(name, QUANT_STRATEGY_DIR).cls
        r = run_backtest(candles, cls, symbol=sym, interval="5m", leverage=10.0,
                         slippage=0.0002, fee_rate=0.0004)
        assert r["total_return"] > 0, f"{name} 应正收益，实际 {r['total_return']}"
