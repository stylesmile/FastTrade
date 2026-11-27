"""参数优化用户入口测试：Schema 与路由注册。

背景：optimizer.py 的 grid/random 寻优此前只被 tests 直接 import，无 API 入口，
用户不可达。本测试锁定 QuantOptimizeSchema 校验与 /optimize 路由存在。
"""

from app.modules.quant.backtest.controller import QuantBacktestRouter
from app.modules.quant.runtime.controller import QuantLiveRouter  # noqa: F401 - 触发路由发现
from app.modules.quant.schema import QuantOptimizeSchema


def test_optimize_schema_defaults() -> None:
    """寻优参数默认值合理。"""
    s = QuantOptimizeSchema(dataset_id=1, strategy_name="SmaCrossStrategy")
    assert s.mode == "grid"
    assert s.objective == "sharpe"
    assert 0 < s.train_ratio < 1


def test_optimize_route_registered() -> None:
    """/optimize 路由已注册到回测路由器。"""
    paths = {getattr(r, "path", "") for r in QuantBacktestRouter.routes}  # 路由路径集合 | Route paths
    assert "/backtest/optimize" in paths, f"缺少优化路由，现有：{paths}"


def test_optimize_schema_rejects_bad_ratio() -> None:
    """train_ratio 越界应被拒绝。"""
    import pytest
    from pydantic import ValidationError

    with pytest.raises(ValidationError):
        QuantOptimizeSchema(dataset_id=1, strategy_name="X", train_ratio=1.5)
