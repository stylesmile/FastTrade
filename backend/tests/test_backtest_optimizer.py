"""回测参数优化单元测试（不依赖 conftest）。"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from app.modules.quant.backtest.optimizer import optimize_parameters
from app.modules.quant.strategy.api import Strategy


def _candles(count: int = 60) -> list:
    base = datetime(2025, 1, 1, tzinfo=UTC)
    return [
        type(
            "C",
            (),
            {
                "date": (base + timedelta(days=i)).isoformat(),
                "open": 100 + i,
                "high": 101 + i,
                "low": 99 + i,
                "close": 100.5 + i,
                "volume": 100,
            },
        )()
        for i in range(count)
    ]


class GridStrategy(Strategy):
    """用类属性控制开仓时机的测试策略。"""

    param_space = {"entry_bar": [2, 3, 4]}
    entry_bar = 2

    def on_bar(self, api, candles, index):
        if index == self.entry_bar:
            api.buy()
        elif index == self.entry_bar + 10:
            api.sell()


class ContinuousStrategy(Strategy):
    """含连续参数，仅 random 模式可用。"""

    param_space = {"entry_bar": [2, 3], "ratio": (0.5, 0.9)}
    entry_bar = 2
    ratio = 0.8

    def on_bar(self, api, candles, index):
        if index == 2:
            api.buy()
        elif index == 20:
            api.sell()


def test_grid_optimization_explores_all_combinations() -> None:
    results = optimize_parameters(_candles(), GridStrategy, mode="grid", symbol="T", interval="1d")

    assert len(results) == 3
    assert {r.params["entry_bar"] for r in results} == {2, 3, 4}
    assert all(r.validation_return is not None for r in results)


def test_results_sorted_by_objective_desc() -> None:
    results = optimize_parameters(_candles(), GridStrategy, mode="grid", symbol="T", interval="1d")
    objectives = [r.objective for r in results]
    assert objectives == sorted(objectives, reverse=True)


def test_random_optimization_respects_trials_and_seed() -> None:
    first = optimize_parameters(
        _candles(), ContinuousStrategy, mode="random", trials=5, seed=7, symbol="T", interval="1d"
    )
    second = optimize_parameters(
        _candles(), ContinuousStrategy, mode="random", trials=5, seed=7, symbol="T", interval="1d"
    )
    assert len(first) == 5
    assert [r.params for r in first] == [r.params for r in second]


def test_grid_rejects_continuous_param() -> None:
    try:
        optimize_parameters(_candles(), ContinuousStrategy, mode="grid", symbol="T", interval="1d")
    except ValueError as exc:
        assert "连续区间" in str(exc)
    else:
        raise AssertionError("grid 模式应拒绝连续参数")


def test_missing_param_space_raises() -> None:
    class NoSpace(Strategy):
        def on_bar(self, api, candles, index):
            pass

    try:
        optimize_parameters(_candles(), NoSpace, mode="grid", symbol="T", interval="1d")
    except ValueError as exc:
        assert "param_space" in str(exc)
    else:
        raise AssertionError("缺少 param_space 应报错")


def test_objective_total_return() -> None:
    results = optimize_parameters(
        _candles(), GridStrategy, mode="grid", objective="total_return", symbol="T", interval="1d"
    )
    objectives = [r.objective for r in results]
    assert objectives == sorted(objectives, reverse=True)
