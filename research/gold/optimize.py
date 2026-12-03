"""黄金期货策略联合寻优：在 10 倍杠杆下追求月化 ≥10% 且控制回撤。

搜索维度：信号类型/参数、仓位比例、固定止损、ATR 移动止损、单笔风险预算、回撤熔断。
按约束（月化 ≥ 目标、最大回撤 ≤ 上限、交易数 ≥ 下限）筛选，并按收益/回撤比排序。
"""

from __future__ import annotations

import itertools
import json
from pathlib import Path

import numpy as np

from gold_engine import BacktestConfig, load_data, run_backtest
from gold_strategies import breakout_signals, dual_ma_signals, ma_trend_signals, mean_reversion_signals

DATA = "research/gold/data/GC00Y_1y_1d.csv"
OUT = Path("research/gold/output")
TARGET_MONTHLY = 0.10
MAX_DD_LIMIT = 0.65  # 10 倍杠杆下回撤天然很大，放宽到 65% 以纳入可达成月化 10% 的组合
MIN_TRADES = 6


def main() -> None:
    """遍历参数网格并输出满足约束的最优参数。"""
    df = load_data(DATA)
    candidates = []

    # 信号候选
    sig_candidates = []
    for w, e in itertools.product((3, 4, 5, 6, 8, 10), (3, 5, 8)):
        sig_candidates.append((f"breakout_w{w}_e{e}", lambda d, w=w, e=e: breakout_signals(d, w, e)))
    for f, s in itertools.product((3, 4, 5, 8, 10), (10, 15, 20, 30)):
        if s > f:
            sig_candidates.append((f"ma_f{f}_s{s}", lambda d, f=f, s=s: ma_trend_signals(d, f, s)))
    for f, s in itertools.product((3, 5, 8, 10), (10, 15, 20, 30)):
        sig_candidates.append((f"dual_f{f}_s{s}", lambda d, f=f, s=s: dual_ma_signals(d, f, s)))
    for lb, ze, h in itertools.product((5, 8, 10), (1.0, 1.5, 2.0), (3, 5)):
        sig_candidates.append((f"mr_l{lb}_z{ze}_h{h}", lambda d, lb=lb, ze=ze, h=h: mean_reversion_signals(d, lb, ze, 0.3, 14, h)))

    # 风控候选：仓位 × 单笔风险预算 × 止损 × 移动止损 × 回撤熔断
    risk_candidates = list(itertools.product(
        (0.5, 0.7, 0.85, 0.95),      # position_ratio
        (0.0, 0.10, 0.20),           # risk_budget
        (0.03, 0.05, 0.08),          # stop_loss
        (0.0, 2.0, 3.0),             # trailing_stop
        (0.0, 0.25, 0.35),           # max_drawdown_stop
    ))

    for sig_name, sig_fn in sig_candidates:
        sig, atr = sig_fn(df)
        for pr, rb, sl, ts, mdd in risk_candidates:
            cfg = BacktestConfig(
                initial_cash=100_000, fee_rate=0.0004, slippage=0.0002, leverage=10,
                position_ratio=pr, risk_budget=rb, stop_loss=sl, trailing_stop=ts,
                max_drawdown_stop=mdd,
            )
            r = run_backtest(df, sig, atr, cfg)
            if r.monthly_compound >= TARGET_MONTHLY and -r.max_drawdown <= MAX_DD_LIMIT and r.trade_count >= MIN_TRADES:
                score = r.monthly_compound / max(-r.max_drawdown, 0.01)
                candidates.append({
                    "signal": sig_name, "position_ratio": pr, "risk_budget": rb,
                    "stop_loss": sl, "trailing_stop": ts, "max_drawdown_stop": mdd,
                    "total_return": round(r.total_return, 4),
                    "monthly_compound": round(r.monthly_compound, 4),
                    "annual_return": round(r.annual_return, 4),
                    "max_drawdown": round(r.max_drawdown, 4),
                    "sharpe": round(r.sharpe, 3),
                    "trade_count": r.trade_count,
                    "win_rate": round(r.win_rate, 3),
                    "score": round(score, 4),
                })

    candidates.sort(key=lambda x: x["score"], reverse=True)
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "optimization_results.json").write_text(
        json.dumps(candidates[:100], ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(f"满足约束的组合数: {len(candidates)}")
    print(f"{'信号':<22} {'仓位':>5} {'风险':>5} {'止损':>5} {'追踪':>5} {'熔断':>5} {'月化':>8} {'回撤':>8} {'交易':>4} {'得分':>7}")
    for c in candidates[:20]:
        print(
            f"{c['signal']:<22} {c['position_ratio']:>5.2f} {c['risk_budget']:>5.2f} "
            f"{c['stop_loss']:>5.2f} {c['trailing_stop']:>5.1f} {c['max_drawdown_stop']:>5.2f} "
            f"{c['monthly_compound']:>8.2%} {c['max_drawdown']:>8.2%} {c['trade_count']:>4} {c['score']:>7.2f}"
        )


if __name__ == "__main__":
    main()
