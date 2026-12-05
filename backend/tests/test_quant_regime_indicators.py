"""市场状态判别指标契约测试：ADX 与 Kaufman 效率系数。

趋势/震荡自适应策略需要判别市场状态，但核心指标库只有 SMA/EMA/RSI/MACD/BB/ATR/KDJ，
缺少 ADX（趋势强度）与 Efficiency Ratio（趋势效率）。此前策略只能在自己的文件里
重复实现，既不可复用也无法在实盘/回测间共享。本测试要求把它们纳入核心库与 TradeAPI。
"""

from app.modules.quant.strategy.api import TradeAPI
from app.modules.quant.strategy.indicators import adx, efficiency_ratio


def _series(n: int = 80) -> tuple[list[float], list[float], list[float]]:
    """构造带趋势的确定性行情。"""
    close = [100.0 + i * 0.5 for i in range(n)]
    high = [c + 1.0 for c in close]
    low = [c - 1.0 for c in close]
    return high, low, close


def test_adx_shape_and_range() -> None:
    """ADX 返回三条等长序列，前置未成熟位为 None，成熟后落在 0~100。"""
    high, low, close = _series()
    a, pdi, mdi = adx(high, low, close, 14)
    assert len(a) == len(close) == len(pdi) == len(mdi)
    assert a[0] is None and a[13] is None
    mature = [v for v in a if v is not None]
    assert mature and all(0 <= v <= 100 for v in mature)
    assert pdi[-1] is not None and mdi[-1] is not None
    assert pdi[-1] > mdi[-1]  # 上涨行情 +DI 应大于 -DI


def test_efficiency_ratio_shape_and_range() -> None:
    """效率系数等长、前置 None、成熟后落在 0~1；纯趋势应接近 1。"""
    high, low, close = _series()
    er = efficiency_ratio(close, 20)
    assert len(er) == len(close)
    assert er[0] is None and er[18] is None
    mature = [v for v in er if v is not None]
    assert mature and all(0 <= v <= 1 for v in mature)
    assert mature[-1] > 0.9  # 单调上涨 → 效率接近 1


def test_trade_api_exposes_regime_indicators() -> None:
    """TradeAPI 应暴露 adx/efficiency_ratio，与 ema/rsi 同构。"""
    from datetime import UTC, datetime, timedelta

    from app.modules.quant.strategy.api import Candle

    base = datetime(2025, 1, 1, tzinfo=UTC)
    candles = [
        Candle(
            (base + timedelta(hours=i)).isoformat(),
            100.0 + i * 0.5,
            101.0 + i * 0.5,
            99.0 + i * 0.5,
            100.5 + i * 0.5,
            1000.0,
        )
        for i in range(80)
    ]
    api = TradeAPI(candles, initial_cash=10000.0)
    api.set_index(79)  # 推进到最新一根，指标序列才会成熟
    assert hasattr(api, "adx") and callable(api.adx)
    assert hasattr(api, "efficiency_ratio") and callable(api.efficiency_ratio)
    a, pdi, mdi = api.adx(14)
    assert len(a) == 80 and a[-1] is not None
    er = api.efficiency_ratio(20)
    assert len(er) == 80 and er[-1] is not None
