"""共享账户归属守卫的回归测试（L7）。

背景：多实例共享同一交易所账户时，每个实例对账后都把账户全量仓位记到自己账上，
导致"各实例分配之和 > 账户真实仓位"（unknown < 0）。旧逻辑对 unknown<0 一律 ALLOW，
恰好在最爱踩踏的场景下放行（A 的止损平掉 B 的仓）。修复后：
- 轻微滞后（在容忍比例内）仍 ALLOW；
- 显著超额分配（双计数）应 BLOCK 并告警。
"""

from app.modules.quant.execution.ownership import evaluate_ownership


def test_severe_over_allocation_blocks() -> None:
    """分配远超账户仓位（共享账户双计数）应 BLOCK。"""
    # 账户真实 10，两个实例各记 10 → 分配合计 20，unknown=-10
    from app.modules.quant.execution.ownership import OwnershipSnapshot

    evaluation = evaluate_ownership(
        OwnershipSnapshot(account_qty=10.0, allocated_qty=20.0, tolerance=1e-8),
        block_over_allocation=True,  # 共享账户场景显式开启
    )
    assert evaluation.unknown_qty < 0
    assert evaluation.decision == "BLOCK", "显著超额分配说明共享账户双计数，必须拦截开仓"


def test_minor_stale_snapshot_still_allows() -> None:
    """轻微滞后（分配略超账户，在 5% 容差内）仍 ALLOW，避免误伤。"""
    from app.modules.quant.execution.ownership import OwnershipSnapshot

    evaluation = evaluate_ownership(OwnershipSnapshot(account_qty=100.0, allocated_qty=101.0, tolerance=1e-8))
    assert evaluation.decision == "ALLOW", "1% 的滞后属正常快照延迟，不应拦截"


def test_exact_allocation_allows() -> None:
    """分配恰好等于账户仓位时 ALLOW。"""
    from app.modules.quant.execution.ownership import OwnershipSnapshot

    evaluation = evaluate_ownership(OwnershipSnapshot(account_qty=10.0, allocated_qty=6.0, protected_qty=4.0))
    assert evaluation.decision == "ALLOW"
