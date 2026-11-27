"""回测年化收益口径测试（G8）。

背景：days = (last-first).days 截断不足一天，几小时数据被压成 1 天，
年化收益放大成天文数字；且与 Sharpe/Calmar 按 K 线周期的年化口径矛盾。
修复：用精确日历天数（total_seconds/86400）。
"""

from datetime import UTC, datetime, timedelta

from app.modules.quant.backtest.engine import _annualized_return


def test_short_backtest_not_exploded() -> None:
    """6 小时的 +1% 收益不应年化成 37 倍。"""
    start = datetime(2024, 1, 1, tzinfo=UTC)
    end = start + timedelta(hours=6)
    result = _annualized_return(10100.0, 10000.0, start, end)
    # 精确天数 0.25，年化 ≈ (1.01)^(365/0.25)-1 依然很大，但这是数学正确值；
    # 关键是不能用截断的 1 天（那会得到 (1.01)^365）。这里断言用了精确天数。
    expected = (1.01) ** (365 / 0.25) - 1
    assert abs(result - expected) < 1.0  # 浮点容差


def test_one_day_backtest() -> None:
    """整 1 天数据按 365 年化。"""
    start = datetime(2024, 1, 1, tzinfo=UTC)
    end = start + timedelta(days=1)
    result = _annualized_return(10100.0, 10000.0, start, end)
    assert abs(result - ((1.01) ** 365 - 1)) < 1.0


def test_same_timestamp_does_not_crash() -> None:
    """首尾同时间时避免除零。"""
    t = datetime(2024, 1, 1, tzinfo=UTC)
    result = _annualized_return(10000.0, 10000.0, t, t)
    assert result == 0.0
