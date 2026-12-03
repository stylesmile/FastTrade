"""多窗口稳健性检验：同一参数在多个历史一年窗口上是否都能达标。

若某参数只在最后一个窗口达标、其余窗口亏损，即为过拟合；
若多个窗口都能达到月化 ≥10%，才具备参考价值。
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np

from gold_engine import BacktestConfig, load_data, run_backtest
from gold_strategies import breakout_signals, dual_ma_signals, ma_trend_signals

DATA_7Y = "user_data/data/binance/futures/GC00Y_1d.csv"
RESULTS = Path("research/gold/output/optimization_results.json")
# 多个互不重叠/半重叠的一年窗口（用 7 年数据切）
WINDOWS = [
    ("2019-12~2020-12", "2019-12-01", "2020-12-01"),
    ("2020-12~2021-12", "2020-12-01", "2021-12-01"),
    ("2021-12~2022-12", "2021-12-01", "2022-12-01"),
    ("2022-12~2023-12", "2022-12-01", "2023-12-01"),
    ("2023-12~2024-12", "2023-12-01", "2024-12-01"),
    ("2024-12~2025-12", "2024-12-01", "2025-12-01"),
    ("2025-12~2026-12", "2025-12-01", "2026-12-01"),  # 样本内（寻优用）
]


def make_signal(name: str, df):
    """按参数名重建信号。"""
    parts = name.split("_")
    if parts[0] == "dual":
        return dual_ma_signals(df, int(parts[1][1:]), int(parts[2][1:]))
    if parts[0] == "ma":
        return ma_trend_signals(df, int(parts[1][1:]), int(parts[2][1:]))
    if parts[0] == "breakout":
        return breakout_signals(df, int(parts[1][1:]), int(parts[2][1:]))
    raise ValueError(name)


def main() -> None:
    """对寻优 Top 组合逐窗口回测，统计达标窗口数。"""
    top = json.loads(RESULTS.read_text(encoding="utf-8"))[:15]
    full = load_data(DATA_7Y)
    print(f"{'参数':<20} {'达标窗口':>8} " + " ".join(f"{w[0][:11]:>8}" for w in WINDOWS))
    robust = []
    for c in top:
        monthly_by_window = []
        for _, start, end in WINDOWS:
            mask = (full["date"] >= start) & (full["date"] <= end)
            sub = full.loc[mask].reset_index(drop=True)
            if len(sub) < 60:
                monthly_by_window.append(np.nan)
                continue
            sig, atr = make_signal(c["signal"], sub)
            cfg = BacktestConfig(
                initial_cash=100_000, fee_rate=0.0004, slippage=0.0002, leverage=10,
                position_ratio=c["position_ratio"], risk_budget=c["risk_budget"],
                stop_loss=c["stop_loss"], trailing_stop=c["trailing_stop"],
                max_drawdown_stop=c["max_drawdown_stop"],
            )
            r = run_backtest(sub, sig, atr, cfg)
            monthly_by_window.append(r.monthly_compound)
        hit = sum(1 for m in monthly_by_window if np.isfinite(m) and m >= 0.10)
        cells = " ".join(f"{m:>8.1%}" if np.isfinite(m) else f"{'--':>8}" for m in monthly_by_window)
        print(f"{c['signal']:<20} {hit:>4}/{len(WINDOWS)}   {cells}")
        if hit >= 3:
            robust.append((c, monthly_by_window, hit))
    print(f"\n多个窗口(≥3个)均达标的参数数量: {len(robust)}")
    out = Path("research/gold/output/multi_window_results.json")
    out.write_text(
        json.dumps([{"params": c, "monthly_by_window": [float(m) if np.isfinite(m) else None for m in ms], "hits": h}
                    for c, ms, h in robust], ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


if __name__ == "__main__":
    main()
