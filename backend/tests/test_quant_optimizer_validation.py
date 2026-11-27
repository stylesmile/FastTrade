"""参数优化验证集参与筛选测试（G11）。

背景：optimizer 算出 validation_return 却只按训练集 objective 排序，验证集完全不参与，
过拟合防护无效。修复：有验证集时优先按验证集收益排序（训练集目标作为次级键）。
"""

from app.modules.quant.backtest.optimizer import OptimizationResult, rank_optimization_results


def test_validation_set_drives_ranking() -> None:
    """训练集目标高但验证集差的组合应排在验证集好的组合之后。"""
    overfit = OptimizationResult(params={"p": 1}, objective=5.0, total_return=0.5, validation_return=-0.2, metrics={})
    robust = OptimizationResult(params={"p": 2}, objective=3.0, total_return=0.3, validation_return=0.25, metrics={})
    ranked = rank_optimization_results([overfit, robust], use_validation=True)
    assert ranked[0].params["p"] == 2, "验证集收益高的应排前面"


def test_fallback_to_objective_without_validation() -> None:
    """无验证集时仍按训练集目标排序。"""
    a = OptimizationResult(params={"p": 1}, objective=5.0, total_return=0.5, validation_return=None, metrics={})
    b = OptimizationResult(params={"p": 2}, objective=3.0, total_return=0.3, validation_return=None, metrics={})
    ranked = rank_optimization_results([a, b], use_validation=True)
    assert ranked[0].params["p"] == 1, "无验证集时按训练集目标"


def test_explicit_disable_validation() -> None:
    """显式关闭验证集排序时按训练集目标。"""
    a = OptimizationResult(params={"p": 1}, objective=5.0, total_return=0.5, validation_return=-0.2, metrics={})
    b = OptimizationResult(params={"p": 2}, objective=3.0, total_return=0.3, validation_return=0.25, metrics={})
    ranked = rank_optimization_results([a, b], use_validation=False)
    assert ranked[0].params["p"] == 1
