"""收益优化回归测试：移动止损不得截断利润，目标利润必须能触发。

根因：旧版 trailing_stop=3% 让赢家只锁 3%、亏家吃满 4~6%，目标利润 15% 几乎
从不触发（BTC/ETH 全年 0 次止盈），形成"截断利润、放任亏损"的负期望。
修复：关闭移动止损，按品种设定 4~12% 的可达目标利润与更紧的固定止损。
"""

from app.config.path_conf import QUANT_STRATEGY_DIR
from app.modules.quant.backtest.engine import load_candles, run_backtest
from app.modules.quant.data.service import resolve_dataset_csv
from app.modules.quant.strategy.loader import load_strategy

CASES = {
    "双向趋势网格BTC": ("user_data/data/binance/futures/BTCUSDT_1h.csv", "BTCUSDT"),
    "双向趋势网格ETH": ("user_data/data/binance/futures/ETHUSDT_1h.csv", "ETHUSDT"),
    "双向趋势网格XAU": ("user_data/data/binance/futures/PAXGUSDT_1h.csv", "PAXGUSDT"),
}


def _run(name: str, path: str, symbol: str) -> dict:
    candles = load_candles(resolve_dataset_csv(path))
    info = load_strategy(name, QUANT_STRATEGY_DIR)
    return run_backtest(candles, info.cls, symbol=symbol, interval="1h", leverage=10.0, slippage=0.0002, fee_rate=0.0004)


def test_trailing_stop_disabled_for_all_three() -> None:
    """移动止损必须关闭，否则赢家被 3% 截断。"""
    for name in CASES:
        info = load_strategy(name, QUANT_STRATEGY_DIR)
        assert float(info.cls.trailing_stop) == 0.0, f"{name} 不应启用移动止损"


def test_target_profit_is_reachable() -> None:
    """目标利润必须显著低于旧版 15%，让止盈真正触发。"""
    for name in CASES:
        info = load_strategy(name, QUANT_STRATEGY_DIR)
        assert 0.04 <= float(info.cls.target_profit) <= 0.12, f"{name} 目标利润不可达"


def test_all_three_strategies_positive_on_real_data() -> None:
    """三策略在真实 365 天数据上都应取得正收益（10 倍杠杆，真实费率）。"""
    for name, (path, symbol) in CASES.items():
        result = _run(name, path, symbol)
        assert result["total_return"] > 0, f"{name} 收益应转正，实际 {result['total_return']}"
        closed = [t for t in result["trades"] if t["pnl"] is not None]
        assert any("take_profit" in t["reason"] for t in closed), f"{name} 应有目标止盈成交"


def test_buy_and_hold_outperformed() -> None:
    """优化后应显著跑赢同期买入持有。"""
    for name, (path, symbol) in CASES.items():
        result = _run(name, path, symbol)
        assert result["total_return"] > result["buy_hold_return"], f"{name} 应跑赢买入持有"
