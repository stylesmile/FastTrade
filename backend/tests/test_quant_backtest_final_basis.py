"""回测末根成交口径可配置测试。

背景：回测默认 final_fill_basis='close'（末根信号按收盘撮合），实盘必须等下一根开盘、
末根信号永不成交。用户无法从 API 选择 'skip' 口径与实盘对齐。本测试锁定 schema
接受该参数并能透传到引擎。
"""

from app.modules.quant.schema import QuantBacktestCreateSchema


def test_schema_accepts_final_fill_basis() -> None:
    """回测创建参数可接受 final_fill_basis（close/skip）。"""
    schema = QuantBacktestCreateSchema(
        dataset_ids=[1],
        strategy_name="SmaCrossStrategy",
        final_fill_basis="skip",
    )
    assert schema.final_fill_basis == "skip"


def test_schema_defaults_to_close() -> None:
    """默认仍为 close，保持历史回测结果可复现。"""
    schema = QuantBacktestCreateSchema(dataset_ids=[1], strategy_name="SmaCrossStrategy")
    assert schema.final_fill_basis == "close"


def test_schema_rejects_invalid_basis() -> None:
    """非法口径被拒绝。"""
    import pytest
    from pydantic import ValidationError

    with pytest.raises(ValidationError):
        QuantBacktestCreateSchema(dataset_ids=[1], strategy_name="SmaCrossStrategy", final_fill_basis="invalid")
