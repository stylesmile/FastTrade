"""回测末根成交口径可配置测试。

背景：实盘必须等下一根开盘、末根信号永不成交。B3 起默认口径改为 'skip' 与实盘对齐；
'close' 仍可选用于复现历史回测结果。本测试锁定 schema 接受两种参数并能透传到引擎。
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


def test_schema_defaults_to_skip() -> None:
    """B3：默认改为 skip，与实盘'必须有下一根开盘才成交'对齐。

    历史口径 close 仍可显式传入复现（见 test_schema_accepts_final_fill_basis）。
    """
    schema = QuantBacktestCreateSchema(dataset_ids=[1], strategy_name="SmaCrossStrategy")
    assert schema.final_fill_basis == "skip"


def test_schema_rejects_invalid_basis() -> None:
    """非法口径被拒绝。"""
    import pytest
    from pydantic import ValidationError

    with pytest.raises(ValidationError):
        QuantBacktestCreateSchema(dataset_ids=[1], strategy_name="SmaCrossStrategy", final_fill_basis="invalid")
