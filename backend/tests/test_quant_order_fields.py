"""订单重数量与快照恢复时保留单笔成本/maker 字段的回归测试。

背景：
    ``_replace_qty`` 与 ``AccountLedger.from_snapshot`` 重建 ``OrderRequest`` 时
    只复制了 7 个字段，丢了 ``fee_rate_override`` / ``slippage_override`` /
    ``is_maker`` / ``exchange_order_id``。策略指定的单笔费率、滑点和 maker 标记
    在模拟盘/实盘路径被清空，导致三种模式的成本口径不一致（审计 B3）。
"""

from app.modules.quant.execution.base import AccountLedger, OrderRequest
from app.modules.quant.execution.runner import _replace_qty

# OrderRequest 中必须在重建时被完整保留的字段（除 qty 外）
_PRESERVED_FIELDS = (
    "side",
    "signal_price",
    "reason",
    "symbol",
    "client_order_id",
    "exchange_order_id",
    "qty_ratio",
    "fee_rate_override",
    "slippage_override",
    "is_maker",
)


def _full_order() -> OrderRequest:
    """构造一个所有字段都被显式赋值的订单请求。"""
    return OrderRequest(
        side="buy",
        qty=10.0,
        signal_price=100.0,
        reason="entry_long",
        symbol="BTCUSDT",
        client_order_id="ft-1",
        exchange_order_id="EX-1",
        qty_ratio=0.0,
        fee_rate_override=0.0002,
        slippage_override=0.001,
        is_maker=True,
    )


def test_replace_qty_preserves_all_per_order_fields() -> None:
    """重数量后除 qty 外的所有字段必须原样保留。"""
    order = _full_order()
    capped = _replace_qty(order, 4.0)
    assert capped.qty == 4.0
    for field_name in _PRESERVED_FIELDS:
        assert getattr(capped, field_name) == getattr(order, field_name), (
            f"字段 {field_name} 在 _replace_qty 后丢失"
        )


def test_replace_qty_returns_same_object_when_unchanged() -> None:
    """数量未变时应返回原对象，避免多余分配。"""
    order = _full_order()
    assert _replace_qty(order, 10.0) is order


def test_from_snapshot_preserves_remainder_per_order_fields() -> None:
    """待补订单经快照序列化/恢复后必须保留单笔成本与 maker 字段。"""
    ledger = AccountLedger(10000.0)
    ledger.remainders = [_full_order()]
    restored = AccountLedger.from_snapshot(ledger.snapshot())
    assert len(restored.remainders) == 1
    remainder = restored.remainders[0]
    for field_name in _PRESERVED_FIELDS:
        assert getattr(remainder, field_name) == getattr(_full_order(), field_name), (
            f"字段 {field_name} 在快照恢复后丢失"
        )


def test_maker_fee_survives_ratio_resize() -> None:
    """比例单按成交价重算数量后 maker 费率标记必须保留，确保三模式成本口径一致。"""
    # 比例单的 qty_ratio>0 会触发 _replace_qty 重算路径；maker 标记不能因此丢失。
    order = OrderRequest(
        side="buy",
        qty=10.0,
        signal_price=100.0,
        reason="entry_long",
        qty_ratio=0.5,
        fee_rate_override=0.0002,
        is_maker=True,
    )
    resized = _replace_qty(order, 8.0)
    assert resized.fee_rate_override == 0.0002
    assert resized.is_maker is True
