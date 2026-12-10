"""组合回测纯函数：按权重合并成员净值曲线并汇总指标。

成员回测各自持有初始资金 cash_i 与净值曲线 equity_i(t)，本模块把不同资金规模、
不同日期覆盖的成员曲线统一映射为组合总资金口径，不依赖数据库与网络。
"""

from __future__ import annotations

from typing import Any

from .metrics import drawdown_periods, monthly_returns


def merge_equity_curves(
    components: list[dict[str, Any]],
    weights: list[float],
    total_cash: float,
) -> list[dict[str, Any]]:
    """按权重合并成员净值曲线为组合净值曲线。

    成员收益率 r_i(t) = equity_i(t) / cash_i；某成员在 t 无点时按前向填充取
    最近一次净值，首点之前取 1.0（未开始交易，收益为零）。组合净值
    E(t) = total_cash * Σ w_i * r_i(t)。日期取所有成员日期的并集升序。

    参数:
        components: 成员结果列表，每项含 initial_cash 与 equity_curve | Member results.
        weights: 与成员一一对应的资金权重 | Member weights.
        total_cash: 组合总资金 | Portfolio total cash.

    返回:
        list[dict]: 组合净值点，每项含 date(ISO8601) 与 equity | Merged curve points.
    """
    if not components or not weights:  # 空输入直接返回空曲线 | Empty input yields empty curve
        return []  # 无净值点 | No points

    # 逐成员整理为按日期升序的 (date, equity) 列表，便于前向填充
    # Per-member sorted (date, equity) pairs for forward filling.
    series: list[tuple[float, float, list[tuple[str, float]]]] = []  # (weight, cash, points)
    all_dates: set[str] = set()  # 日期并集 | Union of dates
    for component, weight in zip(components, weights, strict=False):  # 遍历成员与权重 | Iterate members with weights
        cash = float((component or {}).get("initial_cash") or 0.0)  # 成员初始资金 | Member initial cash
        if cash <= 0:  # 非法资金跳过该成员 | Skip invalid cash
            continue
        pairs: list[tuple[str, float]] = []  # 该成员有效净值点 | Valid points
        for point in (component or {}).get("equity_curve") or []:  # 遍历净值点 | Iterate points
            date = str(point.get("date") or "")  # 日期文本 | Date text
            equity = point.get("equity")  # 净值 | Equity
            if not date or equity is None:  # 非法点跳过 | Skip invalid point
                continue
            try:  # 数值转换 | Numeric conversion
                pairs.append((date, float(equity)))  # 记录净值点 | Record point
            except (TypeError, ValueError):  # 非法数值跳过 | Skip invalid value
                continue
            all_dates.add(date)  # 登记日期 | Register date
        if pairs:  # 仅保留有有效净值的成员 | Keep members with valid points
            series.append((float(weight), cash, sorted(pairs, key=lambda item: item[0])))  # 保存升序净值 | Store sorted points

    curve: list[dict[str, Any]] = []  # 组合曲线 | Portfolio curve
    for date in sorted(all_dates):  # 按日期升序 | Ascending dates
        weighted_return = 0.0  # 加权收益累加 | Weighted return accumulator
        for weight, cash, points in series:  # 逐成员计算 r_i(t) | Per-member return
            last = cash  # 首点前按 1.0 收益（净值=初始资金）| Before first point, return 1.0
            for point_date, equity in points:  # 扫描成员日期 | Scan member dates
                if point_date > date:  # 超出当前日期即停止 | Stop at future dates
                    break
                last = equity  # 前向填充：取不晚于当前日期的最近净值 | Forward fill with latest known equity
            weighted_return += weight * (last / cash)  # 累加加权收益率 | Accumulate weighted return
        curve.append({"date": date, "equity": round(float(total_cash) * weighted_return, 6)})  # 追加组合净值点 | Append portfolio point
    return curve  # 返回合并曲线 | Return merged curve


def summarize_portfolio(
    curve: list[dict[str, Any]],
    total_cash: float,
    *,
    interval: str,
) -> dict[str, Any]:
    """汇总组合回测摘要指标，复用统一的月度收益与回撤区间口径。

    参数:
        curve: 组合净值曲线（date 升序、含 equity）| Portfolio equity curve.
        total_cash: 组合初始总资金，用于首月基准 | Initial total cash for first-month base.
        interval: K 线周期，透传给指标模块 | Candle interval.

    返回:
        dict: 含 total_return/max_drawdown/monthly_returns/drawdown_periods 的摘要 | Summary dict.
    """
    peak = 0.0  # 历史峰值 | Running peak
    worst = 0.0  # 最大回撤 | Worst drawdown
    for point in curve:  # 扫描净值 | Scan curve
        equity = float(point.get("equity") or 0.0)  # 当前净值 | Current equity
        peak = max(peak, equity)  # 更新峰值 | Update peak
        if peak > 0:  # 避免除零 | Avoid division by zero
            worst = max(worst, (peak - equity) / peak)  # 当前回撤取最大 | Track worst drawdown
    final_equity = float(curve[-1].get("equity") or 0.0) if curve else 0.0  # 期末净值 | Final equity
    total_return = final_equity / float(total_cash) - 1.0 if total_cash > 0 else 0.0  # 总收益率 | Total return
    return {  # 摘要结果 | Summary result
        "total_return": round(total_return, 6),  # 总收益率 | Total return
        "max_drawdown": round(worst, 6),  # 最大回撤 | Max drawdown
        "monthly_returns": monthly_returns(curve, initial_cash=float(total_cash)),  # 月度收益 | Monthly returns
        "drawdown_periods": drawdown_periods(curve),  # 回撤区间 | Drawdown periods
        "interval": interval,  # 记录周期便于核对 | Record interval for traceability
    }  # 摘要结束 | End of summary
