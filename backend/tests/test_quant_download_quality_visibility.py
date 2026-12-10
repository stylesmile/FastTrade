"""下载质量报告后端返回链可见性测试。

背景：data.service.download_binance_data 生成 data_quality，
需确认 controller 返回中确实含该字段（前端类型由另一 agent 处理）。
本测试锁定 controller 把 service 返回的 data_quality 原样放进响应信封。
"""

import asyncio
from unittest.mock import AsyncMock

from app.modules.quant.data import controller as data_controller
from app.modules.quant.schema import QuantDataDownloadSchema


def test_download_controller_forwards_data_quality() -> None:
    """controller 返回信封的 data 中应保留 data_quality。"""
    captured: dict = {}

    async def fake_download(params, *, db=None, auth=None):
        """模拟下载服务返回带 data_quality 的摘要。"""
        captured["params"] = params
        return {
            "name": "binance_BTCUSDT_1h",
            "row_count": 3,
            "downloaded": 3,
            "data_quality": {
                "ohlc_violations": 1,
                "zero_volume_bars": 1,
                "duplicate_timestamps": 0,
                "time_gaps": 0,
            },
        }

    original = data_controller.download_binance_data
    data_controller.download_binance_data = AsyncMock(side_effect=fake_download)
    try:
        params = QuantDataDownloadSchema(symbol="BTC/USDT", interval="1h")
        response = asyncio.run(
            data_controller.download_quant_data_controller(params, auth=None, db=object())
        )
        import json

        body = json.loads(response.body)
        assert body["data"]["data_quality"]["ohlc_violations"] == 1
        assert body["data"]["data_quality"]["zero_volume_bars"] == 1
    finally:
        data_controller.download_binance_data = original
