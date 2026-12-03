"""收益优化回归测试：移动止损不得截断利润，目标利润必须能触发。

根因：旧版 trailing_stop=3% 让赢家只锁 3%、亏家吃满 4~6%，目标利润 15% 几乎
从不触发（BTC/ETH 全年 0 次止盈），形成"截断利润、放任亏损"的负期望。
修复：关闭移动止损，按品种设定 4~12% 的可达目标利润与更紧的固定止损。

测试使用**确定性合成行情**（慢熊 + 周期震荡）而非共享 CSV：
共享 CSV 会被其他测试覆写成合成数据（价格从 100 起），导致 buy&hold 出现
数百倍失真值，测试不稳定。合成行情构造为买入持有 -30%、网格策略正收益，
恰好检验"网格在熊市中靠双向与目标止盈获利"的核心契约。
"""

import math
from datetime import UTC, datetime, timedelta

from app.config.path_conf import QUANT_STRATEGY_DIR
from app.modules.quant.backtest.engine import run_backtest
from app.modules.quant.strategy.api import Candle
from app.modules.quant.strategy.loader import load_strategy

STRATEGIES = ("双向趋势网格BTC", "双向趋势网格ETH", "双向趋势网格XAU")


def _bear_candles(n: int = 1000, trend: float = -0.0003, amp: float = 0.025, period: float = 40) -> list[Candle]:
    """生成确定性慢熊+震荡行情（无随机、无未来数据）。"""
    base = datetime(2025, 1, 1, tzinfo=UTC)
    out: list[Candle] = []
    for i in range(n):
        base_px = 100.0 * (1 + trend * i)
        price = base_px * (1 + amp * math.sin(i / period * 2 * math.pi + 1))
        prev = out[-1].close if out else price
        out.append(
            Candle(
                (base + timedelta(hours=i)).isoformat(),
                prev,
                max(prev, price) * 1.004,
                min(prev, price) * 0.996,
                price,
                1000.0,
            )
        )
    return out


_CANDLES = _bear_candles()


def _run(name: str) -> dict:
    info = load_strategy(name, QUANT_STRATEGY_DIR)
    return run_backtest(_CANDLES, info.cls, symbol="TEST", interval="1h", leverage=10.0, slippage=0.0002, fee_rate=0.0004)


def test_trailing_stop_disabled_for_all_three() -> None:
    """移动止损必须关闭，否则赢家被 3% 截断。"""
    for name in STRATEGIES:
        info = load_strategy(name, QUANT_STRATEGY_DIR)
        assert float(info.cls.trailing_stop) == 0.0, f"{name} 不应启用移动止损"


def test_target_profit_is_reachable() -> None:
    """目标利润必须显著低于旧版 15%，让止盈真正触发。"""
    for name in STRATEGIES:
        info = load_strategy(name, QUANT_STRATEGY_DIR)
        assert 0.04 <= float(info.cls.target_profit) <= 0.12, f"{name} 目标利润不可达"


def test_all_three_strategies_positive_on_bear_series() -> None:
    """三策略在慢熊行情上都应取得正收益（10 倍杠杆，真实费率）。"""
    for name in STRATEGIES:
        result = _run(name)
        assert result["total_return"] > 0, f"{name} 收益应转正，实际 {result['total_return']}"
        closed = [t for t in result["trades"] if t["pnl"] is not None]
        assert any("take_profit" in t["reason"] for t in closed), f"{name} 应有目标止盈成交"


def test_buy_and_hold_outperformed() -> None:
    """优化后应显著跑赢同期买入持有。"""
    for name in STRATEGIES:
        result = _run(name)
        assert result["total_return"] > result["buy_hold_return"], f"{name} 应跑赢买入持有"
