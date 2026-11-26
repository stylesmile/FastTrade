"""多策略共享账户的持仓归属守卫（纯计算，不接入实盘执行链）。

背景：当多个策略共用同一个交易所账户时，账户真实仓位应等于
"各策略分配仓位 + 用户手工保护仓位 + 未知差额"。若未知差额超容差仍允许开仓，
可能出现策略互相踩踏（一个策略平掉另一个策略的仓位）。

本模块提供差额计算与开仓拦截判定，供调用方在实盘 tick 中显式接入。
默认不启用——FastTrade 当前每个策略实例使用独立账本与 API Key，
单账户单策略场景下无需此守卫。

接入建议（需在 ``runtime/service.py::run_strategy_tick`` 的 ``sync_from_exchange`` 之后）：
1. 从账户维度汇总所有策略实例的 ``allocated_qty``；
2. 用交易所真实仓位与本模块的 ``evaluate`` 计算未知差额；
3. 若返回 BLOCK，跳过本次开仓（退出/止损类订单不受影响）。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

Decision = Literal["ALLOW", "BLOCK"]


@dataclass(frozen=True)
class OwnershipSnapshot:
    """账户仓位归属快照 | Position ownership snapshot for one account.

    属性:
        account_qty: 交易所账户真实持仓数量（多头为正）。
        allocated_qty: 各策略已分配持仓数量之和。
        protected_qty: 用户手工仓位（不归任何策略，应单独保护）。
        tolerance: 允许的差异绝对量（避免浮点噪声误判）。
    """

    account_qty: float
    allocated_qty: float
    protected_qty: float = 0.0
    tolerance: float = 1e-8


@dataclass(frozen=True)
class OwnershipEvaluation:
    """守卫判定结果 | Guard evaluation result."""

    unknown_qty: float
    decision: Decision
    reason: str


def evaluate_ownership(
    snapshot: OwnershipSnapshot,
    *,
    max_unknown_ratio: float = 0.05,
    block_over_allocation: bool = False,
) -> OwnershipEvaluation:
    """计算未知差额并给出开仓拦截建议。

    公式：``未知差额 = 账户真实仓位 - 策略分配 - 用户保护``。
    拦截条件：未知差额为正且超过 ``账户真实仓位 × max_unknown_ratio``
    或超过 tolerance——表示存在无法归属的仓位，继续开仓风险高。

    参数:
        snapshot: 归属快照。
        max_unknown_ratio: 允许的最大未知仓位占比（默认 5%）。
        block_over_allocation: 为 True 时，显著超额分配（分配 > 账户，共享账户双计数）
            判定为 BLOCK；默认 False 保持历史语义（视为快照滞后，允许退出类操作）。
            共享账户场景由 runtime/service.py 显式开启。

    返回:
        OwnershipEvaluation: 含未知差额、ALLOW/BLOCK 判定与原因。
    """
    if max_unknown_ratio < 0:
        raise ValueError("max_unknown_ratio 不能为负")

    account = float(snapshot.account_qty)
    allocated = float(snapshot.allocated_qty)
    protected = float(snapshot.protected_qty)
    tolerance = float(snapshot.tolerance)

    unknown = account - allocated - protected
    if abs(unknown) <= tolerance:
        return OwnershipEvaluation(unknown_qty=0.0, decision="ALLOW", reason="仓位完全归属")

    # 未知差额为负（策略分配 > 账户真实仓位）：
    # - 轻微超额（在 ratio 容差内）通常是快照滞后，允许退出类操作；
    # - 显著超额（L7）：多实例共享账户时每个实例对账后都把账户全量仓位记到自己账上，
    #   分配合计会远超账户真实仓位（如账户 10、两实例各记 10 → 分配 20），
    #   此时 A 的止损会平掉 B 的仓，必须 BLOCK 开仓并告警。
    if unknown < 0:
        over_threshold = max(tolerance, account * max_unknown_ratio)
        if block_over_allocation and abs(unknown) > over_threshold:
            return OwnershipEvaluation(
                unknown_qty=unknown,
                decision="BLOCK",
                reason=f"策略分配超过账户仓位 {abs(unknown):.8g}（阈值 {over_threshold:.8g}），"
                       f"疑似共享账户双计数，禁止开仓直至人工核对",
            )
        return OwnershipEvaluation(
            unknown_qty=unknown,
            decision="ALLOW",
            reason="策略分配略超账户仓位（轻微快照滞后），建议尽快对账",
        )

    threshold = max(tolerance, account * max_unknown_ratio)
    if unknown > threshold:
        return OwnershipEvaluation(
            unknown_qty=unknown,
            decision="BLOCK",
            reason=f"未知仓位 {unknown:.8g} 超过阈值 {threshold:.8g}，拒绝开仓直至人工核对",
        )
    return OwnershipEvaluation(unknown_qty=unknown, decision="ALLOW", reason="未知仓位在容差内")


def is_entry_allowed(evaluation: OwnershipEvaluation) -> bool:
    """开仓是否允许：仅 BLOCK 时拒绝；退出/止损类订单应绕过此判定。"""
    return evaluation.decision == "ALLOW"
