"""L1：事前风控的活动委托计数必须来自真实挂单，而非恒为 0。

背景：LiveExecutor._active_orders 注释称"由调用方/交易所回报更新"，但全仓无更新点，
即使配置了 ActiveOrderLimitRule 也永不触发。修复：执行器提供 _resolve_active_orders()
从交易所 openOrders 实时取数；查询失败且配置了活动委托规则时 fail-closed 拒绝开仓。
"""

import asyncio
from unittest.mock import MagicMock

from app.core.exceptions import CustomException
from app.modules.quant.execution.base import AccountLedger, OrderRequest
from app.modules.quant.execution.rules import ActiveOrderLimitRule
from app.modules.quant.execution.runner import LiveExecutor


def _executor_with_rules(rules: list) -> LiveExecutor:
    """构造注入指定规则、带假客户端的 LiveExecutor。"""
    ledger = AccountLedger(10_000.0, fee_rate=0.001)
    executor = LiveExecutor(ledger, dry_run=False, api_key="k", api_secret="s", pretrade_rules=rules)
    client = MagicMock()
    client.symbol_info.return_value = {"base_asset": "BTC", "quote_asset": "USDT"}
    client.normalize_qty.return_value = 1.0
    # 已挂 5 笔本系统订单
    client.open_orders.return_value = [{"clientOrderId": f"ft-i1-x-{i}", "orderId": i} for i in range(5)]
    executor._client = client
    return executor


def test_resolve_active_orders_reads_exchange_open_orders() -> None:
    """活动委托数应来自交易所 openOrders 实时查询。"""
    executor = _executor_with_rules([ActiveOrderLimitRule(max_active=10)])
    count = asyncio.run(executor._resolve_active_orders("BTCUSDT"))
    assert count == 5
    executor._client.open_orders.assert_called_once_with("BTCUSDT")


def test_active_order_rule_blocks_when_limit_reached() -> None:
    """真实挂单数达到阈值时，事前风控拒绝开仓。"""
    executor = _executor_with_rules([ActiveOrderLimitRule(max_active=3)])
    # 5 笔挂单 >= 上限 3 → 应拒绝
    try:
        asyncio.run(
            executor.execute(
                OrderRequest(side="buy", qty=1.0, signal_price=100.0, symbol="BTCUSDT", reason="entry_long"),
                100.0,
                depth=(5.0, 5.0),  # 真实模式开仓需要盘口深度
            )
        )
    except CustomException as exc:
        assert "活动委托" in str(exc)
    else:
        raise AssertionError("活动委托达上限时应拒绝开仓")


def test_active_order_query_failure_fails_closed() -> None:
    """配置了活动委托规则但查询失败时，必须拒绝开仓（fail-closed）。"""
    executor = _executor_with_rules([ActiveOrderLimitRule(max_active=3)])
    executor._client.open_orders.side_effect = CustomException(msg="网络错误")
    try:
        asyncio.run(executor._resolve_active_orders("BTCUSDT", fail_closed=True))
    except CustomException as exc:
        assert "无法确认" in str(exc) or "网络错误" in str(exc)
    else:
        raise AssertionError("活动委托查询失败且配置了规则时应 fail-closed")
