"""P2：模拟盘一致性不一致时 fail-closed（挡开仓、放平仓），支持灰度开关。

设计：纯函数 decide_consistency_block 根据告警与配置决定是否阻断，
阻断状态持久化到 account 快照的 consistency_blocked 字段，下一 tick 读取。
配置 QUANT_PAPER_CONSISTENCY_BLOCK=1 时生效（默认 0，灰度）。
"""

from app.modules.quant.runtime.service import decide_consistency_block


def test_no_alert_no_block() -> None:
    """无告警不阻断。"""
    assert decide_consistency_block(alert=None, block_enabled=True) is False


def test_alert_blocks_when_enabled() -> None:
    """有告警且开关开启 → 阻断开仓。"""
    assert decide_consistency_block(alert="账本漂移", block_enabled=True) is True


def test_alert_only_warns_when_disabled() -> None:
    """开关关闭（默认灰度）时只告警不阻断。"""
    assert decide_consistency_block(alert="账本漂移", block_enabled=False) is False


def test_persisted_flag_blocks_next_tick() -> None:
    """上一 tick 持久化的阻断标志在下一 tick 生效。"""
    assert decide_consistency_block(alert=None, block_enabled=True, already_blocked=True) is True
