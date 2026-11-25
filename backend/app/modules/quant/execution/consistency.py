"""账本与成交流水的一致性自检（审计 M2/P4）。

背景：
- 实盘对账（`LiveExecutor.sync_from_exchange`）依赖交易所接口，模拟盘没有这层兜底；
- 两者都可能在"占位已提交、账本未提交"之间崩溃，导致流水与账本不一致；
- `replay_trades` 的窗口可能被条数截断（M2），需要显式告知而不是静默采用。

本模块提供纯函数：用成交流水复算持仓，与账本快照比对，输出可审计的差异报告。
调用方据此决定"是否告警 / 是否以流水为准 / 是否人工介入"，本模块不做任何写入。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class LedgerConsistencyReport:
    """账本一致性报告 | Ledger consistency report.

    属性:
        consistent: 是否在容差内一致。
        ledger_qty: 账本记录的多头持仓。
        replay_qty: 用流水复算的持仓。
        qty_delta: 两者差值（账本 - 复算）。
        replay_complete: 流水窗口是否完整（False 时差异可能来自窗口截断）。
        message: 可读结论。
    """

    consistent: bool
    ledger_qty: float
    replay_qty: float
    qty_delta: float
    replay_complete: bool
    message: str


def check_ledger_consistency(
    *,
    ledger_long_qty: float,
    replay: dict[str, Any] | None,
    tolerance: float = 1e-8,
) -> LedgerConsistencyReport:
    """用成交流水复算结果校验账本持仓是否一致。

    参数:
        ledger_long_qty: 账本快照中的多头持仓。
        replay: `replay_trades` 的返回值（含 long_qty / complete）。
        tolerance: 允许的绝对差异。

    返回:
        LedgerConsistencyReport: 一致性结论与差异明细。
    """
    ledger_qty = float(ledger_long_qty)
    if not replay:  # 没有复算结果（流水不可用）| No replay available
        return LedgerConsistencyReport(
            consistent=True,
            ledger_qty=ledger_qty,
            replay_qty=0.0,
            qty_delta=0.0,
            replay_complete=False,
            message="无成交流水可复算，跳过一致性校验",
        )

    replay_qty = float(replay.get("long_qty") or 0.0)
    complete = bool(replay.get("complete"))
    delta = ledger_qty - replay_qty

    if not complete:  # 窗口被截断，差异不可作为结论 | Truncated window: the delta proves nothing
        return LedgerConsistencyReport(
            consistent=True,
            ledger_qty=ledger_qty,
            replay_qty=replay_qty,
            qty_delta=delta,
            replay_complete=False,
            message=(
                f"成交流水窗口不完整（可能被条数截断），无法判定账本是否一致；"
                f"账本 {ledger_qty:g} / 复算 {replay_qty:g}"
            ),
        )

    if abs(delta) <= tolerance:  # 一致 | Consistent
        return LedgerConsistencyReport(
            consistent=True,
            ledger_qty=ledger_qty,
            replay_qty=replay_qty,
            qty_delta=0.0,
            replay_complete=True,
            message="账本与成交流水一致",
        )

    return LedgerConsistencyReport(
        consistent=False,
        ledger_qty=ledger_qty,
        replay_qty=replay_qty,
        qty_delta=delta,
        replay_complete=True,
        message=(
            f"账本与成交流水不一致：账本 {ledger_qty:g} / 复算 {replay_qty:g}，"
            f"差额 {delta:g}；可能是崩溃丢流水或重复记账，建议人工核对"
        ),
    )
