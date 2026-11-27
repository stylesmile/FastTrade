"""信号 bar 失败重试测试（G4）。

背景：signal_seq 在 tick 前就推进，失败后不回退，导致该根信号永久丢失，
直到下一根信号 bar（最长数小时）。修复：仅在 tick 成功后推进序号。
"""

from app.modules.quant.runtime.service import _advance_signal_seq


def test_failed_tick_keeps_signal_seq() -> None:
    """失败时保留旧序号，下一轮 full_tick 仍为 True，可重试。"""
    assert _advance_signal_seq(5, 6, success=False) == 5


def test_successful_tick_advances_signal_seq() -> None:
    """成功时推进序号，避免同根信号重复处理。"""
    assert _advance_signal_seq(5, 6, success=True) == 6
