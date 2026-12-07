"""共享账户实例级资金分配（纯计算，L3）。

背景：多实例共用同一交易所账户时，账户总现金/持仓属于所有实例共享。
此前对账把账户整体余额写进每个实例账本，导致每个实例都记全量持仓，
归属守卫只能一律禁开仓。本模块提供"按初始资金权重分配现金 + 按实例
自身成交流水归属持仓"的纯函数，供对账层选择使用。

单实例（share=1）行为与旧口径一致，保持向后兼容。
"""

from __future__ import annotations


def compute_account_share(my_initial_cash: float, sibling_initial_cashes: list[float]) -> float:
    """计算本实例占共享账户的资金权重。

    参数:
        my_initial_cash: 本实例初始资金 | This instance's initial cash.
        sibling_initial_cashes: 其它共享账户实例的初始资金 | Siblings' initial cash.

    返回:
        float: 0~1 的份额；总资金为 0 时返回 0（保守，不除零）。
    """
    mine = max(0.0, float(my_initial_cash or 0.0))  # 本实例资金（非负）| Non-negative
    siblings = [max(0.0, float(v or 0.0)) for v in (sibling_initial_cashes or [])]  # 兄弟资金 | Sibling cash
    total = mine + sum(siblings)  # 总资金 | Total
    if total <= 0:  # 除零保护 | Guard division by zero
        return 0.0
    return mine / total  # 权重 | Weight


def allocate_shared_balances(
    *,
    account_cash: float,
    my_replay_qty: float,
    share: float,
    price: float,
) -> dict[str, float]:
    """把账户级余额拆成实例级账本口径。

    现金按资金权重分配；持仓用**本实例自身成交复算值**（已由 clientOrderId
    前缀过滤过的 own_trades 得到），而不是账户全量持仓，避免双计数。

    参数:
        account_cash: 交易所账户计价币总余额 | Account quote balance.
        my_replay_qty: 本实例成交复算的基础资产持仓 | This instance's replayed base qty.
        share: 本实例资金权重（0~1）| Funding share.
        price: 当前价（占位，供扩展）| Current price.

    返回:
        dict: cash / long_qty / short_qty（现货空头恒 0）。
    """
    cash = max(0.0, float(account_cash or 0.0)) * max(0.0, min(1.0, float(share or 0.0)))  # 按份额分配 | Allocate by share
    qty = max(0.0, float(my_replay_qty or 0.0))  # 本实例持仓（非负）| Own replayed qty
    return {"cash": cash, "long_qty": qty, "short_qty": 0.0, "price": float(price or 0.0)}
