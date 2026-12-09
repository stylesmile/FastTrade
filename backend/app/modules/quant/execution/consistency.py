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
    # 空头复算（G13）：默认 0 保持旧调用兼容
    replay_short_qty: float = 0.0
    short_qty_delta: float = 0.0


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


def paper_consistency_alert(report: LedgerConsistencyReport) -> str | None:
    """根据一致性报告决定是否需要告警。

    窗口被 1000 条上限截断时 replay_complete=False，此时即使 ``consistent=True``
    也不能静默通过（否则流水超上限后自检形同虚设）。

    参数:
        report: check_paper_consistency 的报告 | Consistency report.

    返回:
        str | None: 需要告警时返回文案，否则 None。
    """
    if not report.consistent:  # 明确不一致 | Explicit mismatch
        return report.message or "模拟盘账本与成交流水不一致"
    if not report.replay_complete:  # 窗口不完整 | Truncated replay window
        return "模拟盘一致性自检窗口不完整（成交流水可能被截断），本次结果不可信"
    return None  # 一致且完整 | Consistent and complete


def check_paper_consistency(
    *,
    ledger_long_qty: float,
    trades: list[dict[str, Any]] | None,
    ledger_short_qty: float = 0.0,  # 账本空头持仓（G13），默认 0 兼容旧调用 | Ledger short qty
    tolerance: float = 1e-8,
) -> LedgerConsistencyReport:
    """用模拟盘成交流水复算多头持仓并与账本快照对比（审计 B7）。

    模拟盘没有交易所对账兜底，崩溃丢流水后账本与流水会一起漂移且无告警。
    本函数按流水方向（buy 增仓、sell/buycover 相关按 buy 增、sell 减）复算净多头，
    窗口内出现卖出超过买入时视为流水不完整（可能只取到部分历史），不据此判定不一致。

    参数 | Parameters:
        ledger_long_qty: 账本快照中的多头持仓。
        trades: 成交流水列表，每笔含 side/qty。
        tolerance: 允许的绝对差异。

    返回 | Returns:
        LedgerConsistencyReport: 一致性结论与差异明细。
    """
    ledger_qty = float(ledger_long_qty)
    items = [item for item in (trades or []) if isinstance(item, dict)]  # 过滤异常项 | Drop malformed rows
    qty = 0.0  # 复算多头 | Replayed long
    short_qty = 0.0  # 复算空头（G13）| Replayed short
    oversold = False  # 卖出超持仓（窗口不完整）| Sell beyond holdings
    for item in items:  # 逐笔复算 | Replay each fill
        side = str(item.get("side") or "")  # 方向 | Side
        fill_qty = float(item.get("qty") or 0.0)  # 数量 | Quantity
        if fill_qty <= 0:  # 无效数量跳过 | Skip invalid
            continue
        # 多头：buy 增仓、sell 减仓；空头：sellshort 增仓、buycover 减仓（G13）
        if side == "buy":  # 开多/加多 | Long entry/add
            qty += fill_qty
        elif side == "sell":  # 平多 | Long exit
            if fill_qty > qty + tolerance:  # 卖出超过持仓，说明窗口被截断 | Truncated window
                oversold = True  # 标记不完整 | Mark incomplete
            qty = max(0.0, qty - fill_qty)  # 扣减持仓，不为负 | Reduce, floor at zero
        elif side == "sellshort":  # 开空/加空 | Short entry/add
            short_qty += fill_qty  # 增加空头 | Increase short
        elif side == "buycover":  # 平空 | Cover short
            if fill_qty > short_qty + tolerance:  # 平空超过持仓 → 窗口截断 | Truncated window
                oversold = True  # 标记不完整 | Mark incomplete
            short_qty = max(0.0, short_qty - fill_qty)  # 扣减空头 | Reduce short
    delta = ledger_qty - qty  # 账本 - 复算 | Ledger minus replay
    short_delta = float(ledger_short_qty) - short_qty  # 空头差额（G13）| Short delta
    long_short_consistent = abs(short_delta) <= tolerance  # 空头是否一致 | Short consistent
    short_fields = {"replay_short_qty": short_qty, "short_qty_delta": short_delta}  # 空头字段（G13）| Short fields
    if not items:  # 完全无成交流水 | No fill records at all
        # 账本有持仓却一条流水都没有，是"崩溃丢流水/账本被篡改"的不可能状态：
        # 不能再当成"无法判定"放过，必须显式判不一致并告警（空仓初始状态仍合法）。
        # A position with zero fills is impossible in normal operation; treat it as drift.
        has_position = abs(ledger_qty) > tolerance or abs(float(ledger_short_qty)) > tolerance
        return LedgerConsistencyReport(
            consistent=not has_position,
            ledger_qty=ledger_qty,
            replay_qty=qty,
            qty_delta=delta,
            replay_complete=False,
            message=(
                "账本有持仓但无成交流水，疑似丢流水或账本漂移，建议人工核对"
                if has_position
                else "成交流水为空，账本空仓，跳过模拟盘一致性判定"
            ),
            **short_fields,
        )
    if oversold:  # 窗口不完整（卖出超持仓）| Truncated window (sell beyond holdings)
        return LedgerConsistencyReport(
            consistent=True,  # 无法判定，不误报 | Cannot judge; do not false-alarm
            ledger_qty=ledger_qty,
            replay_qty=qty,
            qty_delta=delta,
            replay_complete=False,
            message="成交流水窗口不完整（卖出超过持仓），跳过模拟盘一致性判定",
            **short_fields,
        )
    if abs(delta) <= tolerance and long_short_consistent:  # 多空都一致 | Both sides consistent
        return LedgerConsistencyReport(
            consistent=True,
            ledger_qty=ledger_qty,
            replay_qty=qty,
            qty_delta=0.0,
            replay_complete=True,
            message="模拟盘账本与成交流水一致",
            **short_fields,
        )
    # 多头或空头漂移 | Long or short drift
    detail = (
        f"多头账本 {ledger_qty:g}/复算 {qty:g}（差 {delta:g}）；"
        f"空头账本 {float(ledger_short_qty):g}/复算 {short_qty:g}（差 {short_delta:g}）"
    )  # 明细 | Details
    return LedgerConsistencyReport(
        consistent=False,
        ledger_qty=ledger_qty,
        replay_qty=qty,
        qty_delta=delta,
        replay_complete=True,
        message=f"模拟盘账本与成交流水不一致：{detail}；可能是崩溃丢流水或重复记账，建议人工核对",
        **short_fields,
    )
