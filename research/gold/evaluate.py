"""在一年黄金数据上评估候选策略（默认 10 倍杠杆）。"""

from __future__ import annotations

import numpy as np

from gold_engine import BacktestConfig, load_data, run_backtest
from gold_strategies import (
    breakout_signals,
    combined_signals,
    dual_ma_signals,
    ma_trend_signals,
    mean_reversion_signals,
    momentum_reversion_signals,
)

DATA = "research/gold/data/GC00Y_1y_1d.csv"


def main() -> None:
    """遍历基础参数组合，打印按月化排序的前若干结果。"""
    df = load_data(DATA)
    cfg = BacktestConfig(
        initial_cash=100_000,
        fee_rate=0.0004,
        slippage=0.0002,
        leverage=10,
        position_ratio=0.95,
        stop_loss=0.0,
        trailing_stop=0.0,
        max_drawdown_stop=0.0,
    )
    results = []
    strategies = []
    for fast in (5, 8, 10, 15, 20):
        for slow in (20, 30, 40, 60):
            if slow <= fast:
                continue
            strategies.append((f"ma_{fast}_{slow}", lambda d, f=fast, s=slow: ma_trend_signals(d, f, s)))
    for window in (5, 8, 10, 15, 20):
        for exit_window in (3, 5, 8):
            strategies.append((f"break_{window}_{exit_window}", lambda d, w=window, e=exit_window: breakout_signals(d, w, e)))
    for period in (5, 7, 9, 14):
        for trend in (20, 40, 60):
            strategies.append((f"rsi_{period}_{trend}", lambda d, p=period, t=trend: momentum_reversion_signals(d, p, trend_period=t)))
    for fast in (5, 8, 10):
        for slow in (20, 30, 40):
            if slow <= fast:
                continue
            strategies.append((f"comb_{fast}_{slow}", lambda d, f=fast, s=slow: combined_signals(d, f, s)))
    for lookback in (5, 8, 10, 15, 20):
        for entry in (1.0, 1.5, 2.0):
            for hold in (3, 5, 10):
                strategies.append((
                    f"mr_{lookback}_{entry}_{hold}",
                    lambda d, l=lookback, e=entry, h=hold: mean_reversion_signals(d, l, e, 0.3, 14, h),
                ))
    for fast in (3, 5, 8):
        for slow in (10, 20, 30):
            strategies.append((f"dual_{fast}_{slow}", lambda d, f=fast, s=slow: dual_ma_signals(d, f, s)))

    for name, sig_fn in strategies:
        sig, atr = sig_fn(df)
        r = run_backtest(df, sig, atr, cfg)
        results.append((name, r))

    results.sort(key=lambda x: x[1].monthly_compound, reverse=True)
    print(f"{'策略':<18} {'总收益':>10} {'月化':>10} {'年化':>10} {'回撤':>10} {'夏普':>8} {'交易':>6} {'强平':>6}")
    for name, r in results[:20]:
        print(f"{name:<18} {r.total_return:>10.2%} {r.monthly_compound:>10.2%} {r.annual_return:>10.2%} {r.max_drawdown:>10.2%} {r.sharpe:>8.2f} {r.trade_count:>6} {str(r.liquidated):>6}")


if __name__ == "__main__":
    main()
