"""数据质量检查测试：OHLC 逻辑、缺口、重复时间戳、零成交。

对齐 vnpy data_manager 的数据治理能力，回测前给出可见的质量报告，
避免脏数据产生虚假信号而用户无感知。
"""

from app.modules.quant.data.quality import check_data_quality
from app.modules.quant.strategy.api import Candle


def _candle(date: str, o: float, h: float, low_px: float, c: float, v: float = 1000) -> Candle:
    return Candle(date, o, h, low_px, c, v)


def test_clean_data_no_issues() -> None:
    """干净数据无问题。"""
    candles = [
        _candle("2024-01-01T00:00:00", 10, 12, 9, 11),
        _candle("2024-01-01T01:00:00", 11, 13, 10, 12),
    ]
    report = check_data_quality(candles, interval="1h")
    assert report["total_bars"] == 2
    assert report["issue_count"] == 0


def test_ohlc_logic_violations() -> None:
    """OHLC 逻辑错误：high 小于 open/close、low 大于 open/close。"""
    candles = [
        _candle("2024-01-01T00:00:00", 10, 8, 9, 11),  # high=8 < open=10, close=11
        _candle("2024-01-01T01:00:00", 11, 13, 14, 12),  # low=14 > open=11, close=12
    ]
    report = check_data_quality(candles, interval="1h")
    assert report["ohlc_violations"] == 2
    assert report["issue_count"] > 0


def test_duplicate_timestamps() -> None:
    """重复时间戳检测。"""
    candles = [
        _candle("2024-01-01T00:00:00", 10, 12, 9, 11),
        _candle("2024-01-01T00:00:00", 11, 13, 10, 12),
    ]
    report = check_data_quality(candles, interval="1h")
    assert report["duplicate_timestamps"] == 1


def test_gap_detection() -> None:
    """K 线缺口检测：1h 周期缺一根。"""
    candles = [
        _candle("2024-01-01T00:00:00+00:00", 10, 12, 9, 11),
        _candle("2024-01-01T02:00:00+00:00", 11, 13, 10, 12),  # 缺 01:00
    ]
    report = check_data_quality(candles, interval="1h")
    assert report["time_gaps"] == 1


def test_zero_volume() -> None:
    """零成交量检测。"""
    candles = [_candle("2024-01-01T00:00:00", 10, 12, 9, 11, v=0)]
    report = check_data_quality(candles, interval="1h")
    assert report["zero_volume_bars"] == 1
