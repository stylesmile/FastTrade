"""生成最终交付：达标策略的净值曲线、月度收益与汇总 JSON。"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd

from gold_engine import BacktestConfig, load_data, run_backtest
from gold_strategies import dual_ma_signals

OUT = Path("research/gold/output")
DATA = "research/gold/data/GC00Y_1y_1d.csv"


def main() -> None:
    """运行最终策略并导出净值、月度收益与汇总。"""
    OUT.mkdir(parents=True, exist_ok=True)
    df = load_data(DATA)
    sig, atr = dual_ma_signals(df, fast=8, slow=15)
    cfg = BacktestConfig(
        initial_cash=100_000, fee_rate=0.0004, slippage=0.0002, leverage=10,
        position_ratio=0.95, risk_budget=0.0, stop_loss=0.08,
        trailing_stop=3.0, max_drawdown_stop=0.0,
    )
    r = run_backtest(df, sig, atr, cfg)

    eq = pd.Series(r.equity, index=r.dates)
    eq.to_csv(OUT / "best_equity_curve.csv", header=["equity"])

    # 按自然月统计收益
    month_end = eq.resample("ME").last()
    monthly = month_end.pct_change()
    monthly.iloc[0] = month_end.iloc[0] / 100_000 - 1
    monthly_df = pd.DataFrame({"equity": month_end, "return": monthly})
    monthly_df.to_csv(OUT / "best_monthly_returns.csv")

    summary = {
        "symbol": "GC00Y (COMEX 黄金主连)",
        "data_range": [str(r.dates[0].date()), str(r.dates[-1].date())],
        "bars": len(df),
        "leverage": 10,
        "fee_rate_one_way": 0.0004,
        "slippage_one_way": 0.0002,
        "strategy": "dual_ma(fast=8, slow=15) + ATR移动止损(3.0) + 固定止损(8%) + 95%仓位",
        "total_return": round(r.total_return, 4),
        "monthly_compound": round(r.monthly_compound, 4),
        "annual_return": round(r.annual_return, 4),
        "max_drawdown": round(r.max_drawdown, 4),
        "sharpe": round(r.sharpe, 3),
        "win_rate": round(r.win_rate, 4),
        "trade_count": r.trade_count,
        "liquidated": r.liquidated,
        "monthly_returns": {str(k.date()): round(float(v), 4) for k, v in monthly.items() if np.isfinite(v)},
    }
    (OUT / "final_summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
