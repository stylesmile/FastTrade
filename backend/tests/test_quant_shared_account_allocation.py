"""共享账户实例级资金分配（L3）。

背景：当前对账用账户整体余额覆盖每个实例账本，导致多实例共享账户时
每个实例都记全量持仓，归属守卫只能一律禁开仓。改为按实例自身成交
（clientOrderId 前缀过滤）归属持仓、按初始资金权重分配现金。

本测试锁定两个纯函数：
- compute_account_share：按初始资金权重算本实例应占账户比例
- allocate_shared_balances：把账户总现金/本实例复算持仓拆成实例级快照
"""

from app.modules.quant.execution.allocation import allocate_shared_balances, compute_account_share


def test_share_single_instance() -> None:
    """单实例占 100%。"""
    assert compute_account_share(100000.0, []) == 1.0


def test_share_two_equal_instances() -> None:
    """两个等资金实例各占 50%。"""
    assert compute_account_share(100000.0, [100000.0]) == 0.5


def test_share_weighted() -> None:
    """按初始资金加权。"""
    # 我 30w，兄弟 10w + 10w => 30/(30+10+10) = 0.6
    assert abs(compute_account_share(300000.0, [100000.0, 100000.0]) - 0.6) < 1e-9


def test_share_zero_total_returns_zero() -> None:
    """总资金为 0 时保守返回 0，不除零。"""
    assert compute_account_share(0.0, [0.0]) == 0.0


def test_allocate_cash_by_share_and_qty_from_replay() -> None:
    """现金按份额分配，持仓用本实例复算值（不取账户全量）。"""
    result = allocate_shared_balances(
        account_cash=100000.0,  # 账户总现金
        my_replay_qty=0.5,  # 本实例自身成交复算持仓
        share=0.25,  # 本实例占 25%
        price=100.0,
    )
    assert result["cash"] == 25000.0, "现金按份额分配"
    assert result["long_qty"] == 0.5, "持仓用本实例复算值，不是账户全量"


def test_allocate_single_instance_uses_full_account() -> None:
    """单实例（share=1）保持账户全量，向后兼容。"""
    result = allocate_shared_balances(
        account_cash=100000.0, my_replay_qty=2.0, share=1.0, price=100.0,
    )
    assert result["cash"] == 100000.0
    assert result["long_qty"] == 2.0
