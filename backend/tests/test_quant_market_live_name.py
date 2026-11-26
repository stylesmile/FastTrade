"""三市场实时策略实例名称查重的回归测试（审计 U5）。

背景：web3 的 create_live_strategy 已按 (用户, mode, name) 查重，但 A股/期货的
create_live 完全没有查重，可产生同名实例导致误启动/误删除。本测试锁定：重复名称
（同市场、同模式、未删除）被拒绝。
"""

import pytest
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.core.exceptions import CustomException
from app.modules.quant_market.model import MARKET_MODELS
from app.modules.quant_market.schema import MarketLiveCreateSchema
from app.modules.quant_market.service import create_live


def _params(name: str, mode: str = "paper") -> MarketLiveCreateSchema:
    """构造创建参数。"""
    return MarketLiveCreateSchema(
        name=name, mode=mode, strategy_name="SmaCrossStrategy", symbol="600519.SH", interval="1d"
    )


@pytest.mark.asyncio
@pytest.mark.parametrize("market_key", ["astock", "futures"])
async def test_create_live_rejects_duplicate_name(market_key: str) -> None:
    """同市场、同模式、未删除的同名实例被拒绝。"""
    model = MARKET_MODELS[market_key]["live"]
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(model.metadata.create_all)
    factory = async_sessionmaker(engine, expire_on_commit=False)

    async with factory() as db:
        await create_live(market_key, _params("dup"), db=db)
        with pytest.raises(CustomException, match="同名"):
            await create_live(market_key, _params("dup"), db=db)


@pytest.mark.asyncio
async def test_create_live_allows_same_name_different_mode() -> None:
    """同名称但不同模式（paper/live）应允许。"""
    market_key = "astock"
    model = MARKET_MODELS[market_key]["live"]
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(model.metadata.create_all)
    factory = async_sessionmaker(engine, expire_on_commit=False)

    async with factory() as db:
        await create_live(market_key, _params("dup", "paper"), db=db)
        await create_live(market_key, _params("dup", "live"), db=db)  # 不应抛异常
