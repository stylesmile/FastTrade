"""数据质量门禁：结构性错误（OHLC 违规）应硬拦回测。

门禁策略：
- 硬拦：ohlc_violations > 0（价格关系非法，收益/胜率全部失真）
- 仅告警：time_gaps（节假日）、zero_volume（停牌）、duplicate（已去重）
新增 strict_quality 参数（默认 True），显式 False 可关闭门禁。
"""

from datetime import UTC, datetime, timedelta

import pytest

from app.core.exceptions import CustomException
from app.modules.quant.backtest.engine import run_backtest
from app.modules.quant.strategy.api import Candle, Strategy


class BuyOne(Strategy):
    """首根开多，便于触发回测。"""

    name = "BuyOne"
    timeframe = "1h"
    startup_candle_count = 0

    def on_bar(self, api, candles, index):
        if index == 1 and api.long_qty <= 0:
            api.buy(ratio=0.9, reason="entry")


def _candles(bad_ohlc: bool) -> list[Candle]:
    base = datetime(2024, 1, 1, tzinfo=UTC)
    rows = []
    for i in range(20):
        high = 99.0 if bad_ohlc and i == 5 else 102.0  # 制造 high<open 违规
        rows.append(Candle((base + timedelta(hours=i)).isoformat(), 100.0, high, 99.0, 101.0, 1000))
    return rows


def test_ohlc_violation_blocks_by_default() -> None:
    """OHLC 违规默认硬拦。"""
    with pytest.raises(CustomException, match="OHLC"):
        run_backtest(_candles(True), BuyOne, symbol="X", interval="1h", initial_cash=100000)


def test_strict_quality_false_allows_bad_data() -> None:
    """显式关闭门禁可跑通（用于故意复现脏数据结果）。"""
    result = run_backtest(
        _candles(True), BuyOne, symbol="X", interval="1h", initial_cash=100000, strict_quality=False,
    )
    assert result["data_quality"]["ohlc_violations"] >= 1


def test_clean_data_unaffected() -> None:
    """干净数据不受门禁影响。"""
    result = run_backtest(_candles(False), BuyOne, symbol="X", interval="1h", initial_cash=100000)
    assert result["data_quality"]["ohlc_violations"] == 0
