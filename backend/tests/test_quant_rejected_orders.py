"""M17：被拒订单必须真实记录，不能恒为空。

背景：run_tick 的 submit() 永远 return True，api.py 的 rejected_orders 只在
_submit 返回 False 时追加，导致生产路径 rejected 恒空，前端"被拒订单"区永不显示。
实际上策略的拒绝发生在 StrategyAPI 的各层前置校验（比例非法/熔断/重复开仓/
无持仓/禁空/数量价格非法），这些分支只写日志不记 rejected_orders。

本测试锁定：所有前置校验拒绝都会进 rejected_orders，且日志仍保留。
"""

from app.modules.quant.execution.api import StrategyAPI
from app.modules.quant.execution.base import AccountLedger
from app.modules.quant.strategy.api import Candle


def _candle() -> Candle:
    """构造一根有效价格 K 线，避免当前价为 0 触发价格校验。"""
    return Candle(date="2025-01-01T00:00:00Z", open=100.0, high=101.0, low=99.0, close=100.0, volume=100.0)


def _api(**kwargs) -> StrategyAPI:
    """构造带最小依赖的 StrategyAPI。"""
    ledger = AccountLedger(10_000.0, fee_rate=0.001)
    kwargs.setdefault("candles", [_candle()])
    return StrategyAPI(ledger, submit=lambda order: True, **kwargs)


def test_invalid_ratio_records_rejection() -> None:
    """仓位比例非法 → rejected_orders 有记录。"""
    api = _api()
    assert api.buy(ratio=1.5) is False
    assert len(api.rejected_orders) == 1
    assert "仓位比例无效" in api.rejected_orders[0]
    assert api.logs, "原日志仍应保留"


def test_halted_records_rejection() -> None:
    """回撤熔断禁止开仓 → rejected_orders 有记录。"""
    api = _api()
    api.ledger.halted = True
    assert api.buy() is False
    assert len(api.rejected_orders) == 1
    assert "熔断" in api.rejected_orders[0]


def test_duplicate_entry_records_rejection() -> None:
    """已有持仓重复开仓 → rejected_orders 有记录。"""
    api = _api()
    api.ledger.long_qty = 2.0
    assert api.buy() is False
    assert len(api.rejected_orders) == 1
    assert "重复开仓" in api.rejected_orders[0]


def test_no_position_sell_records_rejection() -> None:
    """无持仓时卖出 → rejected_orders 有记录。"""
    api = _api()
    assert api.sell() is False
    assert len(api.rejected_orders) == 1
    assert "没有多头持仓" in api.rejected_orders[0]


def test_short_disabled_records_rejection() -> None:
    """禁空模式开空 → rejected_orders 有记录。"""
    api = _api(allow_short=False)
    assert api.sellshort() is False
    assert len(api.rejected_orders) == 1
    assert "不支持做空" in api.rejected_orders[0]


def test_submit_failure_still_records_rejection() -> None:
    """_submit 返回 False 时仍按原逻辑记录（保持兼容）。"""
    ledger = AccountLedger(10_000.0, fee_rate=0.001)
    api = StrategyAPI(ledger, submit=lambda order: False, candles=[_candle()])
    assert api.buy() is False
    assert len(api.rejected_orders) == 1
    assert "buy@" in api.rejected_orders[0]


def test_successful_order_not_recorded_as_rejected() -> None:
    """正常受理的下单不应进 rejected_orders。"""
    api = _api()
    assert api.buy(ratio=0.5) is True
    assert api.rejected_orders == []
