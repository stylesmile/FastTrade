"""策略模块契约补齐：模拟盘/实盘的 StrategyAPI 缺少持仓数量属性。

事件模式策略（如 ATR 突破、双向趋势网格）普遍使用 api.long_qty / api.short_qty
判断持仓；回测 TradeAPI 提供这两个属性，但实盘/模拟盘 StrategyAPI 没有，
导致策略在模拟盘/实盘运行时报 AttributeError。本测试要求补齐该契约。
"""

from app.modules.quant.execution.api import StrategyAPI
from app.modules.quant.execution.base import AccountLedger


def _api() -> StrategyAPI:
    ledger = AccountLedger(10000.0)
    ledger.long_qty = 0.5
    ledger.short_qty = 0.25
    return StrategyAPI(ledger, submit=lambda order: True)


def test_strategy_api_exposes_long_qty() -> None:
    """StrategyAPI 应暴露 long_qty，与回测 TradeAPI 同义。"""
    assert _api().long_qty == 0.5


def test_strategy_api_exposes_short_qty() -> None:
    """StrategyAPI 应暴露 short_qty，与回测 TradeAPI 同义。"""
    assert _api().short_qty == 0.25
