"""共享账户实例隔离：client_order_id 带实例标签 + 对账按标签过滤（G5）。

背景：多实例共用账户时，对账用 my_trades 全量流水复算，把别的实例的手续费/
盈亏/成本算到本实例。修复：clientOrderId 内嵌实例短标签，对账时按标签过滤流水。
"""

from app.modules.quant.execution.api import StrategyAPI
from app.modules.quant.execution.base import AccountLedger
from app.modules.quant.execution.reconcile import filter_trades_by_prefix


def test_client_id_includes_instance_tag() -> None:
    """设置实例标签后，client_order_id 含该标签（≤36 字符）。"""
    api = StrategyAPI(AccountLedger(10000.0), submit=lambda _o: True, bar_ts="2026-11-28T00:00:00+00:00")
    api.symbol = "BTCUSDT"
    api.client_id_tag = "i7"  # 实例短标签 | Instance short tag
    cid = api._make_client_id("buy")
    assert "i7" in cid
    assert len(cid) <= 36
    assert cid.startswith("ft-")


def test_client_id_without_tag_unchanged() -> None:
    """未设置实例标签时保持旧格式（兼容单实例）。"""
    api = StrategyAPI(AccountLedger(10000.0), submit=lambda _o: True, bar_ts="2026-11-28T00:00:00+00:00")
    api.symbol = "BTCUSDT"
    cid = api._make_client_id("buy")
    assert cid.startswith("ft-")
    assert "i7" not in cid


def test_filter_trades_by_prefix() -> None:
    """对账按 clientOrderId 标签过滤：只保留本实例的成交。"""
    trades = [
        {"id": 1, "clientOrderId": "ft-i7-BTCUSDT-...-buy-1", "qty": 1.0, "price": 100.0},
        {"id": 2, "clientOrderId": "ft-i9-BTCUSDT-...-sell-1", "qty": 2.0, "price": 101.0},
        {"id": 3, "clientOrderId": "ft-i7-BTCUSDT-...-sell-2", "qty": 0.5, "price": 102.0},
        {"id": 4, "clientOrderId": "MANUAL-ORDER", "qty": 3.0, "price": 103.0},
    ]
    filtered = filter_trades_by_prefix(trades, "ft-i7-")
    assert [t["id"] for t in filtered] == [1, 3]


def test_filter_empty_prefix_returns_all() -> None:
    """无标签（单实例）时不过滤，保持兼容。"""
    trades = [{"id": 1, "clientOrderId": "ft-x"}, {"id": 2, "clientOrderId": "MANUAL"}]
    assert filter_trades_by_prefix(trades, "") == trades
