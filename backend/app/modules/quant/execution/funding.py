"""资金费/借币利息结算（审计 P6）。

背景：模拟盘与回测此前完全不考虑资金费与借币利息，持仓过夜的多空策略
在模拟盘里"免息"，与实盘长期偏离。

设计取舍：
- **不内置费率数据源**：币安 fundingRate 接口需要额外对接与缓存，且历史费率
  回填会影响既有回测结果的可复现性。因此本模块只提供结算算法，
  费率由调用方按实际数据传入（0 表示该结算周期无费用）。
- 资金费按"持仓名义额 × 费率"结算：正费率多头付、空头收；负费率反之。
- 只在显式调用时结算，不影响既有回测/模拟盘口径（默认行为不变）。

This module provides funding-fee settlement math only. Rates are supplied by the caller
because wiring an exchange funding-rate feed would change historical backtest results.
Positive rate: longs pay, shorts receive. Nothing is applied unless explicitly called.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class FundingSettlement:
    """一次资金费结算的结果 | Result of one funding settlement.

    属性:
        long_payment: 多头应付金额（正数表示支出）。
        short_payment: 空头应付金额（正数表示支出）。
        net_payment: 账户净支出（正数表示账户净流出）。
    """

    long_payment: float
    short_payment: float
    net_payment: float


def settle_funding(
    *,
    long_qty: float,
    short_qty: float,
    price: float,
    rate: float,
) -> FundingSettlement:
    """按持仓名义额与费率计算一次资金费结算。

    参数:
        long_qty: 多头持仓数量。
        short_qty: 空头持仓数量。
        price: 结算时的标记价格。
        rate: 本次结算费率（正数表示多头付、空头收）。

    返回:
        FundingSettlement: 多空双方应付金额与账户净支出。

    说明:
        金额以计价币计；rate 为 0 或价格/持仓无效时返回全 0。
    """
    if price <= 0 or rate == 0:  # 无有效价格或费率为 0 | No valid price or zero rate
        return FundingSettlement(long_payment=0.0, short_payment=0.0, net_payment=0.0)

    long_notional = max(0.0, float(long_qty)) * float(price)  # 多头名义额 | Long notional
    short_notional = max(0.0, float(short_qty)) * float(price)  # 空头名义额 | Short notional

    # 正费率：多头付、空头收；负费率：多头收、空头付。
    # Positive rate: longs pay and shorts receive; negative rate reverses it.
    long_payment = long_notional * float(rate)  # 多头应付（负值表示收入）| Long payment (negative means income)
    short_payment = -short_notional * float(rate)  # 空头应付（负值表示收入）| Short payment (negative means income)
    return FundingSettlement(
        long_payment=long_payment,
        short_payment=short_payment,
        net_payment=long_payment + short_payment,
    )


def periods_per_day(interval_hours: float) -> float:
    """把结算周期换算为每日结算次数（用于把周期费率折算成日费率）。

    参数:
        interval_hours: 结算周期（小时），必须为正。

    返回:
        float: 每日结算次数。

    异常:
        ValueError: 周期非正时抛出。
    """
    if interval_hours <= 0:
        raise ValueError("结算周期必须为正数")
    return 24.0 / float(interval_hours)
