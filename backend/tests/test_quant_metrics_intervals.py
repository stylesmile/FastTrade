"""回测绩效年化周期覆盖测试。

背景：schema 支持 15 种 K 线周期，但 metrics._periods_per_year 只映射了 9 种，
2h/6h/8h/12h/3d/1M 会错误回退到日线 365，导致 Sharpe/Sortino/Calmar 年化完全失真。
"""

from app.modules.quant.backtest.metrics import _periods_per_year
from app.modules.quant.schema import BINANCE_INTERVALS


def test_all_supported_intervals_have_annualization_mapping() -> None:
    """每个合法周期都应有年化映射（不能静默回退日线）。"""
    missing = [i for i in BINANCE_INTERVALS if _periods_per_year([], i) == 365 and i != "1d"]
    assert not missing, f"以下周期缺少年化映射，会错误按日线计算：{missing}"


def test_specific_new_intervals() -> None:
    """新增周期的年化期数正确。"""
    assert _periods_per_year([], "2h") == 365 * 12
    assert _periods_per_year([], "6h") == 365 * 4
    assert _periods_per_year([], "8h") == 365 * 3
    assert _periods_per_year([], "12h") == 365 * 2
    assert _periods_per_year([], "3d") == 365 / 3
    assert _periods_per_year([], "1M") == 12
