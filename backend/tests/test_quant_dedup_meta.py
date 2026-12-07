"""load_candles 去重元数据：原始重复行数应可见。

背景：load_candles 会按 date 去重并把重复数记入 logger，但回测结果的
data_quality.duplicate_timestamps 恒为 0（检查的是已去重序列），报告失真。
本测试锁定新增 load_candles_with_meta 返回 (candles, meta)，meta 含 raw_count/dedup_count。
"""

from pathlib import Path

from app.modules.quant.backtest.engine import load_candles, load_candles_with_meta


def _csv(path: Path) -> None:
    """写入含两行重复时间戳的 CSV。"""
    path.write_text(
        "date,open,high,low,close,volume\n"
        "2024-01-01T00:00:00+00:00,10,11,9,10.5,100\n"
        "2024-01-01T00:00:00+00:00,10,11,9,10.5,100\n"  # 重复
        "2024-01-01T01:00:00+00:00,11,12,10,11.5,100\n"
        "2024-01-01T01:00:00+00:00,11,12,10,11.5,100\n",  # 重复
        encoding="utf-8",
    )


def test_load_candles_with_meta_reports_duplicates(tmp_path: Path) -> None:
    """meta 携带去重前的重复行数。"""
    p = tmp_path / "dup.csv"
    _csv(p)
    candles, meta = load_candles_with_meta(p)
    assert len(candles) == 2
    assert meta["raw_count"] == 4
    assert meta["dedup_count"] == 2


def test_backtest_result_shows_raw_duplicates(tmp_path: Path) -> None:
    """回测结果的 data_quality 应显示载入阶段去掉的重复行。"""
    from app.modules.quant.backtest.engine import run_backtest
    from app.modules.quant.strategy.loader import load_strategy

    p = tmp_path / "dup.csv"
    _csv(p)
    candles, meta = load_candles_with_meta(p)
    result = run_backtest(
        candles, load_strategy("SmaCrossStrategy").cls,
        symbol="600519.SH", interval="1d", initial_cash=100000,
        dedup_count=meta["dedup_count"],
    )
    dq = result["data_quality"]
    assert dq["duplicate_timestamps"] == 2, f"应显示原始重复数 2，实际 {dq}"
    assert dq["clean"] is False


def test_load_candles_still_returns_plain_list(tmp_path: Path) -> None:
    """旧接口保持不变（向后兼容）。"""
    p = tmp_path / "dup.csv"
    _csv(p)
    candles = load_candles(p)
    assert isinstance(candles, list)
    assert len(candles) == 2
