"""扩展指标库测试：MACD / 布林带(标准差) / ATR / KDJ。

背景：indicators.py 仅有 SMA/EMA/RSI，示例策略手工拼 MACD、手写方差算布林带，
口径易漂移。本测试锁定新增纯指标函数的正确性（与经典定义一致）。
"""

from app.modules.quant.strategy.indicators import atr, bollinger, kdj, macd, stddev


def test_stddev_sample() -> None:
    """标准差：与手工计算一致（总体标准差）。"""
    values = [2.0, 4.0, 4.0, 4.0, 5.0, 5.0, 7.0, 9.0]
    result = stddev(values, 8)
    assert result[-1] is not None
    # 总体标准差 = sqrt(4) = 2
    assert abs(result[-1] - 2.0) < 1e-9


def test_stddev_immature_is_none() -> None:
    """窗口未填满处为 None。"""
    result = stddev([1.0, 2.0, 3.0], 5)
    assert result == [None, None, None]


def test_macd_structure() -> None:
    """MACD 返回 (dif, dea, macd) 三条等长序列，且前期为 None。"""
    prices = [float(i) for i in range(1, 60)]
    dif, dea, hist = macd(prices)
    assert len(dif) == len(prices) and len(dea) == len(prices) and len(hist) == len(prices)
    assert hist[-1] is not None
    # 上涨序列 DIF 应为正
    assert dif[-1] is not None and dif[-1] > 0
    # MACD 柱 = 2*(DIF-DEA)
    assert abs(hist[-1] - 2 * (dif[-1] - dea[-1])) < 1e-9


def test_bollinger_bands() -> None:
    """布林带：中轨=SMA，上轨=中轨+2σ，下轨=中轨-2σ。"""
    prices = [2.0, 4.0, 4.0, 4.0, 5.0, 5.0, 7.0, 9.0]
    mid, upper, lower = bollinger(prices, 8, num_std=2.0)
    # 均值 5，总体标准差 2 → 上轨 9，下轨 1
    assert mid[-1] == 5.0
    assert abs(upper[-1] - 9.0) < 1e-9
    assert abs(lower[-1] - 1.0) < 1e-9


def test_atr_positive() -> None:
    """ATR 非负，窗口成熟后有值。"""
    high = [10.0 + i * 0.5 for i in range(20)]
    low = [9.0 + i * 0.5 for i in range(20)]
    close = [9.5 + i * 0.5 for i in range(20)]
    result = atr(high, low, close, 14)
    assert result[-1] is not None and result[-1] >= 0


def test_kdj_range() -> None:
    """KDJ 的 K/D/J 值：K、D 在 0~100，J 可超出。"""
    high = [10.0 + i * 0.3 for i in range(30)]
    low = [9.0 + i * 0.3 for i in range(30)]
    close = [9.5 + i * 0.3 for i in range(30)]
    k, d, j = kdj(high, low, close, 9)
    assert k[-1] is not None and 0 <= k[-1] <= 100
    assert d[-1] is not None and 0 <= d[-1] <= 100
    assert j[-1] is not None
