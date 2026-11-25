"""账户级全局风控（审计 M8）。

背景：原风控只有策略级的止损/移动止损/回撤熔断（`execution/risk.py`），
**没有任何账户级约束**：没有单日亏损上限、没有最大持仓名义额、没有全局急停。
多实例并发时风险可以无限叠加——每个策略都"合规"，账户整体却已超限。

本模块提供账户级校验的纯函数，由 `runtime/service.py` 在每轮 tick 开仓前调用；
判定为 BLOCK 时复用 `entries_blocked` 通道禁止开仓（平仓/止损永远放行）。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

Decision = Literal["ALLOW", "BLOCK"]


@dataclass(frozen=True)
class AccountRiskLimits:
    """账户级风控限额（0 表示不启用该项）。

    属性:
        max_daily_loss: 单日最大亏损（计价币绝对值），超过后禁止开仓。
        max_position_notional: 账户最大持仓名义额。
        max_order_notional: 单笔最大下单名义额。
        daily_start_equity: 当日开始时的净值，用于计算当日亏损。
    """

    max_daily_loss: float = 0.0
    max_position_notional: float = 0.0
    max_order_notional: float = 0.0
    daily_start_equity: float = 0.0


@dataclass(frozen=True)
class AccountRiskEvaluation:
    """账户级风控判定结果。"""

    decision: Decision
    reason: str


def evaluate_account_risk(
    *,
    current_equity: float,
    position_notional: float,
    order_notional: float = 0.0,
    limits: AccountRiskLimits,
) -> AccountRiskEvaluation:
    """校验账户级风控限额。

    参数:
        current_equity: 当前账户净值。
        position_notional: 当前账户持仓名义额（按市价）。
        order_notional: 本次拟开仓的名义额（0 表示只做持仓校验）。
        limits: 账户级限额。

    返回:
        AccountRiskEvaluation: ALLOW/BLOCK 与原因。
    """
    # 1) 单日亏损上限
    if limits.max_daily_loss > 0 and limits.daily_start_equity > 0:
        daily_loss = limits.daily_start_equity - float(current_equity)
        if daily_loss >= limits.max_daily_loss:
            return AccountRiskEvaluation(
                decision="BLOCK",
                reason=f"当日亏损 {daily_loss:.4g} 已达上限 {limits.max_daily_loss:.4g}，禁止开仓",
            )

    # 2) 最大持仓名义额
    if limits.max_position_notional > 0:
        projected = float(position_notional) + max(0.0, float(order_notional))
        if projected > limits.max_position_notional:
            return AccountRiskEvaluation(
                decision="BLOCK",
                reason=(
                    f"持仓名义额 {projected:.4g} 将超过上限 "
                    f"{limits.max_position_notional:.4g}，禁止开仓"
                ),
            )

    # 3) 单笔名义额上限
    if limits.max_order_notional > 0 and float(order_notional) > limits.max_order_notional:
        return AccountRiskEvaluation(
            decision="BLOCK",
            reason=(
                f"单笔名义额 {float(order_notional):.4g} 超过上限 "
                f"{limits.max_order_notional:.4g}，禁止开仓"
            ),
        )

    return AccountRiskEvaluation(decision="ALLOW", reason="账户级风控通过")


def is_entry_allowed(evaluation: AccountRiskEvaluation) -> bool:
    """开仓是否允许：仅 BLOCK 时拒绝；平仓/止损应绕过此判定。"""
    return evaluation.decision == "ALLOW"
