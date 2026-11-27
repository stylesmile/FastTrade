"""模拟盘账本与流水一致性自检的回归测试（审计 B7）。

背景：模拟盘没有实盘的对账兜底，崩溃丢流水后账本与流水会一起漂移且无告警。
本测试锁定纯函数：用成交流水复算多头持仓，与账本快照对比，输出可审计的差异。
"""

from app.modules.quant.execution.consistency import check_paper_consistency


def _trade(side: str, qty: float) -> dict:
    return {"side": side, "qty": qty}


def test_consistent_ledger() -> None:
    """流水买 3 卖 1，账本多头 2，判定一致。"""
    report = check_paper_consistency(ledger_long_qty=2.0, trades=[_trade("buy", 3.0), _trade("sell", 1.0)])
    assert report.consistent is True
    assert report.replay_qty == 2.0


def test_drifted_ledger_is_reported() -> None:
    """账本多头 5，流水只买了 3，判定不一致并给出差额。"""
    report = check_paper_consistency(ledger_long_qty=5.0, trades=[_trade("buy", 3.0)])
    assert report.consistent is False
    assert report.qty_delta == 2.0
    assert "人工" in report.message


def test_no_trades_flat_ledger_is_consistent() -> None:
    """无流水且账本空仓，视为一致（跳过）。"""
    report = check_paper_consistency(ledger_long_qty=0.0, trades=[])
    assert report.consistent is True
    assert report.replay_complete is False


def test_short_position_consistency() -> None:
    """G13：空头持仓也应参与一致性校验，漂移要能发现。"""
    # 开空 5 平空 2 → 复算空头 3；账本记 3 → 一致
    report = check_paper_consistency(
        ledger_long_qty=0.0,
        ledger_short_qty=3.0,
        trades=[_trade("sellshort", 5.0), _trade("buycover", 2.0)],
    )
    assert report.consistent is True
    assert report.replay_short_qty == 3.0

    # 账本记 5（漂移）→ 应判定不一致
    drift = check_paper_consistency(
        ledger_long_qty=0.0,
        ledger_short_qty=5.0,
        trades=[_trade("sellshort", 5.0), _trade("buycover", 2.0)],
    )
    assert drift.consistent is False


def test_oversell_flags_incomplete() -> None:
    """卖出超过买入（流水窗口被截断）时标记不完整，不误判不一致。"""
    report = check_paper_consistency(ledger_long_qty=0.0, trades=[_trade("sell", 2.0)])
    assert report.replay_complete is False
    assert report.consistent is True
