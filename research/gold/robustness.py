"""稳健性检验：把一年样本内选出的最优参数放到 7 年数据上逐年验证。"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd

from gold_engine import BacktestConfig, load_data, run_backtest
from gold_strategies import breakout_signals, dual_ma_signals, ma_trend_signals

DATA_7Y = "user_data/data/binance/futures/GC00Y_1d.csv"
RESULTS = Path("research/gold/output/optimization_results.json")


def make_signal(name: str, df: pd.DataFrame):
    """按参数名重建信号函数。"""
    if name.startswith("dual_f"):
        f, s = name.split("_")[1:]
        return dual_ma_signals(df, int(f[1:]), int(s[1:]))
    if name.startswith("ma_f"):
        f, s = name.split("_")[1:]
        return ma_trend_signals(df, int(f[1:]), int(s[1:]))
    if name.startswith("breakout_w"):
        w, e = name.split("_")[1:]
        return breakout_signals(df, int(w[1:]), int(e[1:]))
    raise ValueError(name)


def main() -> None:
    """读取寻优 Top6，在 7 年数据上跑逐年收益并打印。"""
    top = json.loads(RESULTS.read_text(encoding="utf-8"))[:6]
    df = load_data(DATA_7Y)
    print(f"7年数据: {len(df)} 根, {df['date'].iloc[0].date()} ~ {df['date'].iloc[-1].date()}")
    for c in top:
        sig, atr = make_signal(c["signal"], df)
        cfg = BacktestConfig(
            initial_cash=100_000, fee_rate=0.0004, slippage=0.0002, leverage=10,
            position_ratio=c["position_ratio"], risk_budget=c["risk_budget"],
            stop_loss=c["stop_loss"], trailing_stop=c["trailing_stop"],
            max_drawdown_stop=c["max_drawdown_stop"],
        )
        r = run_backtest(df, sig, atr, cfg)
        eq = pd.Series(r.equity, index=r.dates)
        yearly = eq.resample("YE").last().pct_change()
        first_year = eq.resample("YE").last().iloc[0] / 100_000 - 1
        yearly.iloc[0] = first_year
        parts = " ".join(f"{y.year}:{v:+.0%}" for y, v in yearly.items() if np.isfinite(v))
        print(
            f"{c['signal']:<20} pr={c['position_ratio']:.2f} sl={c['stop_loss']:.2f} ts={c['trailing_stop']:.1f} | "
            f"7年总收益={r.total_return:+.0%} 月化={r.monthly_compound:+.1%} 回撤={r.max_drawdown:.0%} 交易={r.trade_count}"
        )
        print(f"    逐年: {parts}")


if __name__ == "__main__":
    main()
