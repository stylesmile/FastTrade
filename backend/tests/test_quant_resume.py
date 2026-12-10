"""下载断点续传水位：resume 参数 + watermark 查询端点（TDD）。

背景：下载每次重拉整个时间窗；大历史归档中断需从头重来。本测试锁定：
1. schema 有 resume 字段；
2. 纯函数 _resume_start_ms 按已有 CSV 最大时间戳计算增量起点（失败/erase/边界回退原起点）；
3. download_binance_data 在 resume=True 时把增量起点传给 fetch_rows 并回写 resumed；
4. 前端依赖的 GET /quant/data/watermark 端点存在并返回水位。
"""

from datetime import datetime
from pathlib import Path

from app.modules.quant.schema import QuantDataDownloadSchema


def _ms(iso: str) -> int:
    """ISO 日期转毫秒时间戳（UTC）。"""
    return int(datetime.fromisoformat(iso.replace("Z", "+00:00")).timestamp() * 1000)


def test_download_schema_has_resume_field() -> None:
    """下载请求 schema 必须提供 resume 开关，默认关闭。"""
    params = QuantDataDownloadSchema(symbol="BTC/USDT", interval="1h")
    assert params.resume is False


def test_resume_start_ms_uses_watermark() -> None:
    """水位 2024-01-02T00:00Z、请求从 2024-01-01 起 → 增量起点为水位前一小时（不早于用户起点）。"""
    from app.modules.quant.data.service import _resume_start_ms

    requested = _ms("2024-01-01T00:00:00+00:00")
    watermark = _ms("2024-01-02T00:00:00+00:00")
    start = _resume_start_ms(
        watermark_ms=watermark,
        requested_start_ms=requested,
        end_ms=_ms("2024-01-05T00:00:00+00:00"),
        interval="1h",
    )
    assert start == watermark - 3600_000  # 回退一根避免漏掉边界 K 线


def test_resume_start_ms_never_before_requested() -> None:
    """水位早于用户起点时不得向前扩大范围。"""
    from app.modules.quant.data.service import _resume_start_ms

    requested = _ms("2024-01-03T00:00:00+00:00")
    start = _resume_start_ms(
        watermark_ms=_ms("2024-01-01T00:00:00+00:00"),
        requested_start_ms=requested,
        end_ms=_ms("2024-01-05T00:00:00+00:00"),
        interval="1h",
    )
    assert start == requested


def test_download_uses_resume_start_and_reports_it(monkeypatch, tmp_path: Path) -> None:
    """resume=True 时 fetch_rows 收到增量起点，结果摘要带 resumed/resume_start。"""
    import app.modules.quant.data.service as svc

    captured: dict = {}

    async def fake_fetch_rows(**kwargs):
        captured.update(kwargs)
        from app.modules.quant.data.binance_download import FetchResult
        return FetchResult(rows=[], requests=0, archive_files=0, missing_periods=[], warnings=[])

    monkeypatch.setattr(svc, "fetch_rows", fake_fetch_rows)
    monkeypatch.setattr(svc, "_download_target_path", lambda *a, **k: tmp_path / "btc.csv")
    monkeypatch.setattr(svc, "_read_csv_rows", lambda path: [
        {"date": "2024-01-02T00:00:00+00:00", "open": 1, "high": 1, "low": 1, "close": 1, "volume": 1},
    ])
    monkeypatch.setattr(svc, "_write_csv_rows", lambda *a: None)
    monkeypatch.setattr(svc, "check_data_quality", lambda *a, **k: {})

    import asyncio

    params = QuantDataDownloadSchema(
        symbol="BTC/USDT", interval="1h", start_time="2024-01-01", end_time="2024-01-05", resume=True,
    )
    result = asyncio.run(svc.download_binance_data(params, db=None))
    assert result.get("resumed") is True, "应从水位续传"
    assert captured.get("start_ms") == _ms("2024-01-02T00:00:00+00:00") - 3600_000


def test_watermark_endpoint_registered() -> None:
    """前端依赖的 watermark 端点必须在 QuantDataRouter 上注册。"""
    from app.modules.quant.data.controller import QuantDataRouter

    paths = {route.path for route in QuantDataRouter.routes}
    assert any("watermark" in p for p in paths), f"未注册 watermark 端点：{paths}"
