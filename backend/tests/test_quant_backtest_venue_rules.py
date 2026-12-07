"""回测应注入交易所过滤规则（与实盘可比）。

背景：backtest/service.py 调用 run_backtest 时未传 min_notional/lot_step/lot_min_qty，
导致实盘会拒的碎单在回测中全部成交，绩效偏乐观。

本测试锁定一个纯辅助函数 ``backtest_venue_kwargs(rules)``：把 symbol_rules 的
结果映射为 run_backtest 的实参；查询失败（空规则）时全部退化为 0（无约束）。
"""

from app.modules.quant.backtest.service import backtest_venue_kwargs


def test_maps_venue_rules_to_backtest_kwargs() -> None:
    """规则字典映射为 min_notional/lot_step/lot_min_qty。"""
    kwargs = backtest_venue_kwargs({"min_notional": 5.0, "step_size": 0.01, "min_qty": 0.1})
    assert kwargs == {"min_notional": 5.0, "lot_step": 0.01, "lot_min_qty": 0.1}


def test_empty_rules_degrade_to_zero() -> None:
    """查询失败（空规则）时退化为 0，不中断回测。"""
    kwargs = backtest_venue_kwargs({})
    assert kwargs == {"min_notional": 0.0, "lot_step": 0.0, "lot_min_qty": 0.0}


def test_partial_rules_keep_zeros() -> None:
    """缺失字段补 0。"""
    kwargs = backtest_venue_kwargs({"min_notional": 5.0})
    assert kwargs == {"min_notional": 5.0, "lot_step": 0.0, "lot_min_qty": 0.0}


def test_string_values_coerced() -> None:
    """字符串数值（交易所返回）安全转 float。"""
    kwargs = backtest_venue_kwargs({"min_notional": "5.0", "step_size": "0.01"})
    assert kwargs["min_notional"] == 5.0
    assert kwargs["lot_step"] == 0.01
