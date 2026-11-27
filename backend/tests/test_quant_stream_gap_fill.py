"""WebSocket 缺口回补测试（G2）。

背景：_check_gap 检测到缺根后调度 _seed 回补，但 push_closed 是 append-only，
缺口中更早的 bar（open_ms < 末根）会被当作"迟到重复"丢弃，导致缺口永远修不好。
修复：_seed 用可插入有序位置的 merge 方法，补进缺失的中间 bar。
"""

from datetime import datetime, timedelta

from app.modules.quant.execution.stream import _open_ms, _Series
from app.modules.quant.strategy.api import Candle


def _candle(idx: int, interval_min: int = 1) -> Candle:
    """构造按分钟递增的 K 线。"""
    t = datetime(2024, 1, 1) + timedelta(minutes=idx * interval_min)
    return Candle(t.isoformat(), 100.0 + idx, 101.0 + idx, 99.0 + idx, 100.5 + idx, 1000)


def test_gap_bar_can_be_inserted_in_order() -> None:
    """缺失的中间 bar 应能插回缓存，保持时间有序。"""
    series = _Series(interval="1m")
    c0, c2, gap = _candle(0), _candle(2), _candle(1)
    series.push_closed(c0, _open_ms(c0.date))
    series.push_closed(c2, _open_ms(c2.date))  # 跳过 idx=1
    # 现在补 idx=1（早于末根 idx=2）——旧 push_closed 会拒绝
    gap_open = _open_ms(gap.date)
    inserted = series.merge_closed(gap, gap_open)  # 新方法：可插入有序位置
    assert inserted is True
    dates = [c.date for c in series.bars]
    assert dates == sorted(dates), "缓存必须保持时间有序"
    assert len(series.bars) == 3, "缺口 bar 应被补进缓存"


def test_duplicate_still_rejected_by_merge() -> None:
    """merge 仍应拒绝完全重复的 bar（幂等）。"""
    series = _Series(interval="1m")
    c0 = _candle(0)
    t0 = _open_ms(c0.date)
    series.push_closed(c0, t0)
    assert series.merge_closed(c0, t0) is False
    assert len(series.bars) == 1
