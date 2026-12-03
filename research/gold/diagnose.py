"""诊断寻优约束：打印不加限制时的最优月化与对应回撤。"""

from __future__ import annotations

import itertools

from gold_engine import BacktestConfig, load_data, run_backtest
from gold_strategies import breakout_signals, dual_ma_signals, ma_trend_signals, mean_reversion_signals


def main() -> None:
    """打印按不同排序口径的前若干组合。"""
    df = load_data("research/gold/data/GC00Y_1y_1d.csv")
    rows = []
    sigs = []
    for w, e in itertools.product((3, 4, 5, 6, 8, 10), (3, 5, 8)):
        sigs.append((f"break_{w}_{e}", lambda d, w=w, e=e: breakout_signals(d, w, e)))
    for f, s in itertools.product((3, 4, 5, 8, 10), (10, 15, 20, 30)):
        if s > f:
            sigs.append((f"ma_{f}_{s}", lambda d, f=f, s=s: ma_trend_signals(d, f, s)))
    for f, s in itertools.product((3, 5, 8, 10), (10, 15, 20, 30)):
        sigs.append((f"dual_{f}_{s}", lambda d, f=f, s=s: dual_ma_signals(d, f, s)))
    for lb, ze, h in itertools.product((5, 8, 10), (1.0, 1.5, 2.0), (3, 5)):
        sigs.append((f"mr_{lb}_{ze}_{h}", lambda d, lb=lb, ze=ze, h=h: mean_reversion_signals(d, lb, ze, 0.3, 14, h)))
    risks = list(itertools.product(
        (0.5, 0.7, 0.85, 0.95), (0.0, 0.10, 0.20), (0.03, 0.05, 0.08),
        (0.0, 2.0, 3.0), (0.0, 0.25, 0.35),
    ))
    for name, fn in sigs:
        sig, atr = fn(df)
        for pr, rb, sl, ts, mdd in risks:
            cfg = BacktestConfig(
                initial_cash=100_000, fee_rate=0.0004, slippage=0.0002, leverage=10,
                position_ratio=pr, risk_budget=rb, stop_loss=sl, trailing_stop=ts, max_drawdown_stop=mdd,
            )
            r = run_backtest(df, sig, atr, cfg)
            rows.append((name, pr, rb, sl, ts, mdd, r.monthly_compound, r.max_drawdown, r.trade_count, r.sharpe, r.liquidated))
    rows.sort(key=lambda x: x[6], reverse=True)
    print(f"{'信号':<18} {'仓':>4} {'险':>4} {'止':>4} {'追':>4} {'熔':>4} {'月化':>8} {'回撤':>8} {'笔':>3} {'夏普':>6} {'爆':>5}")
    for r in rows[:25]:
        print(f"{r[0]:<18} {r[1]:>4.2f} {r[2]:>4.2f} {r[3]:>4.2f} {r[4]:>4.1f} {r[5]:>4.2f} {r[6]:>8.2%} {r[7]:>8.2%} {r[8]:>3} {r[9]:>6.2f} {str(r[10]):>5}")


if __name__ == "__main__":
    main()
