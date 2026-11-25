"""订单成交汇总回归测试（S3 幽灵仓位）。

背景：`order_fill_summary` 此前在 `executedQty<=0` 时回退到请求量，
导致状态未知的订单被记成"全量成交"，凭空产生交易所并不存在的仓位。
"""

from __future__ import annotations

from app.modules.quant.execution.exchange import order_fill_summary


def test_missing_executed_qty_is_not_trustworthy() -> None:
    """executedQty 缺失时不得回退请求量，且标记 qty_known=False。"""
    result = {"status": "NEW"}
    summary = order_fill_summary(result, fallback_qty=1.5, fallback_price=100.0, quote_asset="USDT")
    assert summary["qty"] == 0.0, "不得回退请求量"
    assert summary["qty_known"] is False


def test_zero_executed_qty_is_not_trustworthy() -> None:
    result = {"status": "NEW", "executedQty": "0"}
    summary = order_fill_summary(result, fallback_qty=2.0, fallback_price=50.0, quote_asset="USDT")
    assert summary["qty"] == 0.0
    assert summary["qty_known"] is False


def test_real_fill_is_trustworthy() -> None:
    result = {
        "status": "FILLED",
        "executedQty": "1.25",
        "cummulativeQuoteQty": "125.0",
        "fills": [{"commission": "0.125", "commissionAsset": "USDT", "qty": "1.25", "price": "100.0"}],
    }
    summary = order_fill_summary(result, fallback_qty=1.0, fallback_price=100.0, quote_asset="USDT")
    assert summary["qty"] == 1.25
    assert summary["qty_known"] is True
    assert summary["price"] == 100.0
    assert summary["fee"] == 0.125


def test_partial_fill_keeps_real_quantity() -> None:
    """部分成交应返回真实成交量，而不是请求量。"""
    result = {
        "status": "PARTIALLY_FILLED",
        "executedQty": "0.4",
        "cummulativeQuoteQty": "40.0",
    }
    summary = order_fill_summary(result, fallback_qty=1.0, fallback_price=100.0, quote_asset="USDT")
    assert summary["qty"] == 0.4
    assert summary["qty_known"] is True
