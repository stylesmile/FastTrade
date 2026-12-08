"""B3：末根成交口径默认改为 skip，与实盘对齐。

背景：实盘信号必须等下一根开盘才成交，末根信号永不成交；回测旧默认 'close'
按末根收盘撮合，系统性偏乐观。本测试锁定新默认：
- Schema 默认 skip
- 引擎默认 skip（直接调用 run_backtest 不传时也生效）
- 服务层未显式传时不再注入 close
- 显式 close 仍可用（历史口径可复现）
"""

from app.modules.quant.schema import QuantBacktestCreateSchema


def test_schema_defaults_to_skip() -> None:
    """Schema 默认 skip（与实盘一致）。"""
    schema = QuantBacktestCreateSchema(dataset_ids=[1], strategy_name="SmaCrossStrategy")
    assert schema.final_fill_basis == "skip"


def test_schema_explicit_close_still_allowed() -> None:
    """显式 close 仍可用，便于复现历史结果。"""
    schema = QuantBacktestCreateSchema(dataset_ids=[1], strategy_name="SmaCrossStrategy", final_fill_basis="close")
    assert schema.final_fill_basis == "close"


def test_engine_defaults_to_skip() -> None:
    """引擎默认 skip：直接调用且不传口径时，末根口径记录为 skip。"""
    import inspect

    from app.modules.quant.backtest.engine import run_backtest

    sig = inspect.signature(run_backtest)
    assert sig.parameters["final_fill_basis"].default == "skip"


def test_service_no_longer_forces_close() -> None:
    """服务层不再用 getattr 默认 close 覆盖 schema 的 skip。"""
    from pathlib import Path

    from app.modules.quant.backtest import service as bt_service

    src = Path(bt_service.__file__).read_text(encoding="utf-8")
    assert 'getattr(params, "final_fill_basis", "close")' not in src, "服务层仍在强制 close 默认"
    assert "final_fill_basis=params.final_fill_basis" in src, "服务层应直接透传 schema 的值"
