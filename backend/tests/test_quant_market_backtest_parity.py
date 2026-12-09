"""A股/期货回测与 web3 同口径：交易所过滤规则与末根口径必须透传。

背景：quant_market.service.create_backtest 此前只传 leverage/allow_short，
未注入 min_notional/lot_step/lot_min_qty、final_fill_basis、资金费参数，
导致实盘会拒的碎单在回测全部成交、末根口径与实盘相悖，绩效偏乐观。
本测试锁定：
1. schema 提供 final_fill_basis / funding_rate 字段；
2. market_backtest_kwargs() 把规则+口径组装成引擎实参。
"""

from app.modules.quant.backtest.service import backtest_venue_kwargs
from app.modules.quant_market.schema import MarketBacktestCreateSchema


def test_market_backtest_schema_has_parity_fields() -> None:
    """schema 必须提供末根口径与资金费字段（默认与生产回测一致）。"""
    params = MarketBacktestCreateSchema(dataset_id=1, strategy_name="S")
    assert params.final_fill_basis == "skip"
    assert params.funding_rate == 0.0
    assert params.funding_interval_hours == 8.0


def test_market_backtest_kwargs_applies_venue_rules_and_fill_basis() -> None:
    """市场回测组装的引擎参数应含过滤规则与末根口径，与 web3 一致。"""
    from app.modules.quant_market.service import market_backtest_kwargs

    rules = {"min_notional": 5.0, "step_size": 0.01, "min_qty": 0.1}
    params = MarketBacktestCreateSchema(
        dataset_id=1, strategy_name="S", final_fill_basis="close", funding_rate=0.0001
    )
    kwargs = market_backtest_kwargs(params, rules)

    assert kwargs["min_notional"] == 5.0
    assert kwargs["lot_step"] == 0.01
    assert kwargs["lot_min_qty"] == 0.1
    assert kwargs["final_fill_basis"] == "close"
    assert kwargs["funding_rate"] == 0.0001
    assert kwargs["funding_interval_hours"] == 8.0


def test_market_backtest_kwargs_empty_rules_degrade_to_zero() -> None:
    """规则查询失败时退化为无约束，不中断回测。"""
    from app.modules.quant_market.service import market_backtest_kwargs

    params = MarketBacktestCreateSchema(dataset_id=1, strategy_name="S")
    kwargs = market_backtest_kwargs(params, {})
    assert kwargs["min_notional"] == 0.0
    assert kwargs["lot_step"] == 0.0
    assert backtest_venue_kwargs({})["lot_min_qty"] == 0.0
