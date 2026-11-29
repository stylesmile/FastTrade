"""期货模拟盘/实盘实例杠杆一致性测试。

背景：期货回测已支持 leverage，但 MarketLiveCreateSchema 没有该字段，
导致回测用 10x、模拟盘/实盘永远 1x，违反三模式一致性契约。

本测试锁定：期货 live 实例 Schema 接受 leverage，且落库到实例。
"""

import uuid

from app.modules.quant_market.schema import MarketLiveCreateSchema


def test_futures_live_schema_accepts_leverage() -> None:
    """期货实例 Schema 应支持 leverage，与回测口径一致。"""
    params = MarketLiveCreateSchema(
        name="rb2410-margin",
        mode="paper",
        strategy_name="SmaCrossStrategy",
        symbol="rb2410.SHFE",
        interval="1h",
        leverage=10.0,
    )
    assert params.leverage == 10.0
    assert MarketLiveCreateSchema(
        name="x", mode="paper", strategy_name="x", symbol="x", interval="1h"
    ).leverage == 1.0


def test_futures_live_leverage_persists_in_broker_config(test_client, auth_headers) -> None:
    """创建实例时 leverage 写入 broker_config，供 tick 恢复账本使用。"""
    name = f"ut-lev-{uuid.uuid4().hex[:8]}"
    resp = test_client.post(
        "/quant-futures/live",
        json={
            "name": name,
            "mode": "paper",
            "strategy_name": "SmaCrossStrategy",
            "symbol": "rb2410.SHFE",
            "interval": "1h",
            "leverage": 10.0,
            "broker_config": {"prices": {"rb2410.SHFE": 3500.0}},
        },
        headers=auth_headers,
    )
    assert resp.status_code == 200, resp.text
    inst_id = resp.json()["data"]["id"]

    # 直接查 ORM 确认 broker_config 含杠杆（OutputSchema 不暴露该字段）
    import asyncio

    async def _check():
        from app.core.database import async_db_session
        from app.modules.quant_market.model import MARKET_MODELS

        async with async_db_session() as db:
            model = MARKET_MODELS["futures"]["live"]
            obj = await db.get(model, inst_id)
            return dict(obj.broker_config or {})

    cfg = asyncio.run(_check())
    assert cfg.get("leverage") == 10.0, f"杠杆未写入 broker_config：{cfg}"
    assert cfg.get("prices", {}).get("rb2410.SHFE") == 3500.0, "原 broker_config 不应丢失"
