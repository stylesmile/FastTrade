"""下载结果应携带数据质量报告：脏数据早发现。

背景：check_data_quality 只在回测调用，下载/入库链路不校验，
high<low、负价、零成交等脏数据可静默入库。本测试锁定：
download_binance_data 的返回摘要包含 data_quality 字段，且注意
quality 的 time_gaps 对日线会把非交易日算作缺口（报告可见即可）。
"""

import asyncio
from datetime import UTC, datetime

from app.modules.quant.data import binance_download as bd
from app.modules.quant.data import service
from app.modules.quant.schema import QuantDataDownloadSchema


def test_download_result_includes_data_quality(tmp_path, monkeypatch) -> None:
    """下载结果包含 data_quality 报告（OHLC/重复/缺口/零成交）。"""
    base = datetime(2024, 1, 1, tzinfo=UTC)

    def row(i, *, bad_high=False, zero_vol=False):
        return {
            "date": (base.replace(hour=i)).isoformat(),
            "open": 100.0,
            "high": 99.0 if bad_high else 101.0,  # 故意 high<open 制造违规
            "low": 99.0,
            "close": 100.0,
            "volume": 0.0 if zero_vol else 1000.0,
        }

    async def fake_fetch_rows(*args, **kwargs):
        return bd.FetchResult(rows=[row(0), row(1, bad_high=True), row(2, zero_vol=True)], requests=1)

    monkeypatch.setattr(bd, "fetch_rows", fake_fetch_rows)
    monkeypatch.setattr(service, "fetch_rows", fake_fetch_rows)
    monkeypatch.setattr(service, "QUANT_BINANCE_DIR", tmp_path)
    monkeypatch.setattr(service, "_download_target_path", lambda *a, **k: tmp_path / "q.csv")

    params = QuantDataDownloadSchema(symbol="BTC/USDT", interval="1h", start_time="2024-01-01", end_time="2024-01-02")
    result = asyncio.run(service.download_binance_data(params))  # db=None，无需数据库
    dq = result.get("data_quality")
    assert dq is not None, "下载结果应携带 data_quality"
    assert dq.get("ohlc_violations", 0) >= 1, "应检出 high<open 违规"
    assert dq.get("zero_volume_bars", 0) >= 1, "应检出零成交"
