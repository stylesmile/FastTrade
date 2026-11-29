"""月度收益拆解测试：按净值曲线计算每月收益率。

每月收益 = 当月末净值 / 上月末净值 - 1；首月以上月基准（initial_cash）计算。
"""

from app.modules.quant.backtest.metrics import monthly_returns


def _curve(values: list[tuple[str, float]]) -> list[dict]:
    return [{"date": d, "equity": v} for d, v in values]


def test_monthly_returns_basic() -> None:
    """三个月净值：100→110→121→133.1，每月均 +10%。"""
    curve = _curve([
        ("2024-01-02T00:00:00", 110.0),
        ("2024-01-31T00:00:00", 110.0),  # 1月最后一点
        ("2024-02-01T00:00:00", 115.0),
        ("2024-02-29T00:00:00", 121.0),  # 2月最后一点
        ("2024-03-01T00:00:00", 125.0),
        ("2024-03-31T00:00:00", 133.1),  # 3月最后一点
    ])
    result = monthly_returns(curve, initial_cash=100.0)
    assert [r["month"] for r in result] == ["2024-01", "2024-02", "2024-03"]
    assert abs(result[0]["return"] - 0.10) < 1e-9
    assert abs(result[1]["return"] - 0.10) < 1e-9
    assert abs(result[2]["return"] - 0.10) < 1e-9


def test_monthly_returns_uses_month_end_equity() -> None:
    """每月只用该月最后一个净值点，而非最后一根。"""
    curve = _curve([
        ("2024-01-05T00:00:00", 90.0),
        ("2024-01-20T00:00:00", 105.0),  # 月内高点，应作为1月末基准
        ("2024-02-05T00:00:00", 110.0),
    ])
    result = monthly_returns(curve, initial_cash=100.0)
    assert abs(result[0]["return"] - 0.05) < 1e-9  # 105/100
    assert abs(result[1]["return"] - (110 / 105 - 1)) < 1e-6  # 结果按项目惯例保留 6 位小数


def test_monthly_returns_empty() -> None:
    """空曲线返回空列表。"""
    assert monthly_returns([], initial_cash=100.0) == []


def test_monthly_returns_includes_equity() -> None:
    """结果携带月末净值便于核对。"""
    curve = _curve([("2024-01-31T00:00:00", 120.0)])
    result = monthly_returns(curve, initial_cash=100.0)
    assert result[0]["equity"] == 120.0


def test_backtest_result_contains_monthly_returns() -> None:
    """回测结果应包含 monthly_returns 字段（三模式指标一致）。"""
    from datetime import UTC, datetime, timedelta

    from app.modules.quant.backtest.engine import run_backtest
    from app.modules.quant.strategy.api import Candle
    from app.modules.quant.strategy.loader import load_strategy

    base = datetime(2024, 1, 1, tzinfo=UTC)
    candles = [
        Candle(
            (base + timedelta(days=i)).isoformat(),
            100 + i % 10, 101 + i % 10, 99 + i % 10, 100.5 + i % 10, 1000,
        )
        for i in range(60)
    ]
    info = load_strategy("SmaCrossStrategy")
    result = run_backtest(candles, info.cls, symbol="600519.SH", interval="1d", initial_cash=100000)
    assert "monthly_returns" in result
    assert isinstance(result["monthly_returns"], list)
    assert result["monthly_returns"], "应有至少一个月的收益"
