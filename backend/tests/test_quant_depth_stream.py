"""行情流多档盘口缓存的回归测试（审计 B1）。

验证 @depth5 推送能正确解析为多档数据并供撮合使用，过期/缺档时保守返回 None。
"""

from app.modules.quant.execution.stream import market_stream


def test_apply_depth_and_read_back() -> None:
    """depth5 推送的 bids/asks 能被解析并按方向返回。"""
    market_stream.apply_depth(
        "BTCUSDT",
        [["100", "1.5"], ["99", "2.0"]],  # 买档降序
        [["101", "1.0"], ["102", "3.0"]],  # 卖档升序
    )
    levels = market_stream.depth_levels("BTCUSDT")
    assert levels is not None
    bids, asks = levels
    assert bids == [(100.0, 1.5), (99.0, 2.0)]
    assert asks == [(101.0, 1.0), (102.0, 3.0)]


def test_apply_depth_skips_invalid_rows() -> None:
    """脏数据档位被过滤，不影响有效档。"""
    market_stream.apply_depth(
        "ETHUSDT",
        [["bad", "x"], ["100", "1"]],
        [["101", "2"]],
    )
    levels = market_stream.depth_levels("ETHUSDT")
    assert levels is not None
    assert levels[0] == [(100.0, 1.0)]


def test_depth_levels_missing_returns_none() -> None:
    """未订阅/无数据的交易对返回 None。"""
    assert market_stream.depth_levels("NONEXISTENTPAIR") is None
