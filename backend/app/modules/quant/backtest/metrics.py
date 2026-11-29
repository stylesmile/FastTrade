"""回测增强指标计算：Sharpe / Sortino / Calmar / Profit Factor / VaR / CVaR。

纯函数模块，不依赖 pandas 与数据库；输入为净值曲线与成交明细，
缺失数据返回 0.0 而非抛异常，保证既有回测结果向后兼容。
"""

from __future__ import annotations

import math
from typing import Any

# 年化因子：日线用 365；本模块按"每根 K 线的时间跨度"换算，见 _periods_per_year
TRADING_DAYS_PER_YEAR = 365


def monthly_returns(curve: list[dict[str, Any]], *, initial_cash: float = 0.0) -> list[dict[str, Any]]:
    """按自然月拆解净值曲线，返回每月收益率与月末净值。

    每月收益 = 当月末净值 / 上月末净值 - 1；首月上月基准取 ``initial_cash``
    （为正时）否则取首月第一个净值点。输入按日期升序的净值快照列表。

    参数:
        curve: 净值曲线，每项含 date(ISO8601) 与 equity | Equity curve points.
        initial_cash: 首月基准资金，>0 时作为首月的上月净值 | Base cash for the first month.

    返回:
        list[dict]: 每项含 month(YYYY-MM)/equity(月末净值)/return(月收益率)。
    """
    month_end: dict[str, float] = {}  # 月份 -> 该月最后一个净值 | Month -> last equity
    for point in curve:  # 逐点扫描，后写覆盖同月较早值 | Later points overwrite earlier ones
        date_text = str(point.get("date") or "")  # 日期文本 | Date text
        equity = point.get("equity")  # 净值 | Equity
        if len(date_text) < 7 or equity is None:  # 日期或净值无效 | Invalid point
            continue
        month = date_text[:7]  # YYYY-MM | Year-month
        try:  # 数值转换 | Numeric conversion
            month_end[month] = float(equity)
        except (TypeError, ValueError):  # 非法数值跳过 | Skip invalid
            continue

    result: list[dict[str, Any]] = []  # 月度结果 | Monthly results
    prev = float(initial_cash) if initial_cash and initial_cash > 0 else 0.0  # 上月基准 | Previous month equity
    for month in sorted(month_end):  # 按月份升序 | Ascending months
        equity = month_end[month]  # 月末净值 | Month-end equity
        if prev <= 0:  # 无有效基准（首月且未给 initial_cash）| No valid base
            prev = equity  # 用首月净值作基准，首月收益记为 0 | Use first equity as base
            monthly = 0.0  # 首月收益 0 | Zero for first month
        else:  # 有基准 | Has base
            monthly = equity / prev - 1.0  # 月收益率 | Monthly return
        result.append({"month": month, "equity": round(equity, 6), "return": round(monthly, 6)})  # 追加 | Append
        prev = equity  # 更新基准 | Update base
    return result  # 返回月度列表 | Return monthly list


def _equity_values(curve: list[dict[str, Any]]) -> list[float]:
    """从净值曲线提取净值序列（过滤非法值）。"""
    return [float(p["equity"]) for p in curve if p.get("equity") is not None]


def _period_returns(curve: list[dict[str, Any]]) -> list[float]:
    """从净值曲线计算逐笔收益率序列。

    首根作为基准不产生收益；非法/非正的前值跳过（无法计算收益率）。
    """
    values = _equity_values(curve)
    returns: list[float] = []
    for i in range(1, len(values)):
        prev = values[i - 1]
        if prev > 0:
            returns.append(values[i] / prev - 1.0)
    return returns


def _periods_per_year(curve: list[dict[str, Any]], interval: str) -> float:
    """根据 K 线周期估算年化期数；未知周期按日线 365 处理。"""
    mapping = {
        "1m": 365 * 24 * 60,
        "3m": 365 * 24 * 20,
        "5m": 365 * 24 * 12,
        "15m": 365 * 24 * 4,
        "30m": 365 * 24 * 2,
        "1h": 365 * 24,
        "2h": 365 * 12,
        "4h": 365 * 6,
        "6h": 365 * 4,
        "8h": 365 * 3,
        "12h": 365 * 2,
        "1d": 365,
        "3d": 365 / 3,
        "1w": 52,
        "1M": 12,  # 月线按 12 期/年（与 trading_base 的 30 天月近似一致）
    }
    # 未知周期才回退日线（不应发生在 schema 合法周期内，兜底防御）
    return float(mapping.get(interval, TRADING_DAYS_PER_YEAR))


def buy_hold_return(first_price: float, last_price: float) -> float:
    """买入持有基准收益：首价买入、末价卖出的简单收益率。

    用于超额收益参照（策略收益 - 基准收益），区分 alpha 与市场 beta。
    非法价格（<=0）返回 0。
    """
    if float(first_price) <= 0 or float(last_price) <= 0:  # 非法价格 | Invalid price
        return 0.0  # 无基准 | No benchmark
    return float(last_price) / float(first_price) - 1.0  # 基准收益 | Benchmark return


def drawdown_periods(curve: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """识别净值曲线的回撤区间：峰值→谷底→修复（对齐 vnpy 回撤图）。

    每段返回 peak_date/peak_equity/trough_date/trough_equity/depth/recovery_date
    （未修复时 recovery_date 为 None）。
    """
    points = [(p.get("date"), float(p["equity"])) for p in curve if p.get("equity") is not None]  # 有效点 | Valid points
    if not points:  # 空曲线 | Empty curve
        return []  # 无回撤 | No drawdown
    periods: list[dict[str, Any]] = []  # 回撤区间列表 | Drawdown periods
    peak_date, peak_eq = points[0]  # 初始峰值 | Initial peak
    trough_date, trough_eq = peak_date, peak_eq  # 当前谷底 | Current trough
    in_drawdown = False  # 是否处于回撤中 | In drawdown
    for date, eq in points[1:]:  # 逐点扫描 | Scan point by point
        if eq >= peak_eq:  # 创新高 | New high
            if in_drawdown:  # 回撤修复 | Drawdown recovered
                depth = (peak_eq - trough_eq) / peak_eq if peak_eq > 0 else 0.0  # 回撤深度 | Depth
                periods.append({
                    "peak_date": peak_date, "peak_equity": peak_eq,
                    "trough_date": trough_date, "trough_equity": trough_eq,
                    "depth": round(depth, 6), "recovery_date": date,
                })  # 记录区间 | Record period
                in_drawdown = False  # 退出回撤 | Exit drawdown
            peak_date, peak_eq = date, eq  # 更新峰值 | Update peak
            trough_date, trough_eq = date, eq  # 重置谷底 | Reset trough
        else:  # 低于峰值 | Below peak
            in_drawdown = True  # 进入回撤 | Enter drawdown
            if eq < trough_eq:  # 新低 | New trough
                trough_date, trough_eq = date, eq  # 更新谷底 | Update trough
    if in_drawdown:  # 结束时仍未修复 | Unrecovered drawdown at end
        depth = (peak_eq - trough_eq) / peak_eq if peak_eq > 0 else 0.0  # 回撤深度 | Depth
        periods.append({
            "peak_date": peak_date, "peak_equity": peak_eq,
            "trough_date": trough_date, "trough_equity": trough_eq,
            "depth": round(depth, 6), "recovery_date": None,
        })  # 记录未修复区间 | Record unrecovered period
    return periods  # 返回所有区间 | Return all periods


def _std(values: list[float]) -> float:
    """样本标准差（n-1），不足 2 个样本返回 0。"""
    if len(values) < 2:
        return 0.0
    mean = sum(values) / len(values)
    variance = sum((v - mean) ** 2 for v in values) / (len(values) - 1)
    return math.sqrt(variance)


def calculate_enhanced_metrics(
    curve: list[dict[str, Any]],
    trades: list[dict[str, Any]],
    *,
    interval: str = "1d",
    risk_free_rate: float = 0.0,
    max_drawdown: float = 0.0,
    benchmark_return: float | None = None,  # 基准收益（如 buy&hold），用于超额收益 | Benchmark return for excess
) -> dict[str, float]:
    """计算增强型风险收益指标。

    参数:
        curve: 净值曲线，每个点含 ``equity`` 键。
        trades: 成交明细，每笔含 ``pnl``（已平仓）键。
        interval: K 线周期，用于年化换算。
        risk_free_rate: 年化无风险利率（默认 0）。
        max_drawdown: 最大回撤比例（由引擎已算出，用于 Calmar）。

    返回:
        dict[str, float]: sharpe / sortino / calmar_ratio / profit_factor /
            var_95 / cvar_95 / expectancy。数据不足时对应值为 0.0。
    """
    result = {
        "sharpe": 0.0,
        "sortino": 0.0,
        "calmar_ratio": 0.0,
        "profit_factor": 0.0,
        "var_95": 0.0,
        "cvar_95": 0.0,
        "expectancy": 0.0,
        "benchmark_return": 0.0,  # 基准收益 | Benchmark return
        "excess_return": 0.0,  # 超额收益 | Excess return
    }

    # 基准对比：策略总收益 - 基准收益，区分 alpha 与市场 beta
    if benchmark_return is not None and curve:  # 提供基准且有净值数据 | Benchmark provided
        values = _equity_values(curve)  # 净值序列 | Equity values
        if len(values) >= 2 and values[0] > 0:  # 可计算总收益 | Can compute total return
            strategy_return = values[-1] / values[0] - 1.0  # 策略总收益 | Strategy total return
            result["benchmark_return"] = round(float(benchmark_return), 6)  # 记录基准 | Record benchmark
            result["excess_return"] = round(strategy_return - float(benchmark_return), 6)  # 超额 | Excess

    returns = _period_returns(curve)
    if not returns:
        return result

    periods = _periods_per_year(curve, interval)
    # 年化无风险收益折算到单期
    rf_per_period = risk_free_rate / periods if periods > 0 else 0.0
    excess = [r - rf_per_period for r in returns]

    # Sharpe：超额收益均值 / 标准差 × sqrt(年化期数)
    std = _std(excess)
    if std > 0:
        result["sharpe"] = round((sum(excess) / len(excess)) / std * math.sqrt(periods), 6)

    # Sortino：只用下行标准差（低于目标收益的偏差）
    downside = [min(0.0, r) for r in excess]
    downside_std = _std(downside)
    if downside_std > 0:
        result["sortino"] = round((sum(excess) / len(excess)) / downside_std * math.sqrt(periods), 6)

    # Calmar：年化收益 / 最大回撤
    if max_drawdown > 0:
        total = 1.0
        for r in returns:
            total *= 1.0 + r
        annual = total ** (periods / len(returns)) - 1 if total > 0 else -1.0
        result["calmar_ratio"] = round(annual / max_drawdown, 6)

    # Profit Factor：总盈利 / 总亏损（绝对值）
    pnls = [float(t["pnl"]) for t in trades if t.get("pnl") is not None]
    gross_profit = sum(p for p in pnls if p > 0)
    gross_loss = -sum(p for p in pnls if p < 0)
    if gross_loss > 0:
        result["profit_factor"] = round(gross_profit / gross_loss, 6)
    elif gross_profit > 0:
        result["profit_factor"] = 0.0  # 无亏损样本时不给出无穷大，按 0 处理并在文档说明

    # 单期 VaR 95%（历史模拟法）：取收益分布的 5% 分位；CVaR 为尾部均值
    sorted_returns = sorted(returns)
    index = max(0, int(len(sorted_returns) * 0.05) - 1)
    var = sorted_returns[index]
    result["var_95"] = round(var, 6)
    tail = sorted_returns[: index + 1]
    if tail:
        result["cvar_95"] = round(sum(tail) / len(tail), 6)

    # Expectancy：平均每笔已平仓盈亏
    if pnls:
        result["expectancy"] = round(sum(pnls) / len(pnls), 6)

    return result
