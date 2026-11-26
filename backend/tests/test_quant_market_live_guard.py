"""A股/期货柜台"假实盘"护栏测试。

背景：XTPBroker/CTPBroker 只是 SimulatedBroker 空壳，未接真实 SDK，
place_order 从未被生产调用。若允许创建 mode=live 且 dry_run=False 的实例，
用户会误以为在真实报单，实际全是本地虚拟撮合。护栏：
1. 拒绝创建"真实下单"的柜台实例（fail-closed）；
2. 账户初始快照带价（净值正确）；
"""

import pytest
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.core.exceptions import CustomException
from app.modules.quant_market.model import MARKET_MODELS
from app.modules.quant_market.schema import MarketLiveCreateSchema
from app.modules.quant_market.service import create_live


def _params(mode: str, dry_run: bool) -> MarketLiveCreateSchema:
    """构造实例参数。"""
    return MarketLiveCreateSchema(
        name=f"test-{mode}-{dry_run}",
        mode=mode,  # type: ignore[arg-type]
        strategy_name="SmaCrossStrategy",
        symbol="600519.SH",
        interval="1d",
        dry_run=dry_run,
    )


@pytest.mark.asyncio
@pytest.mark.parametrize("market_key", ["astock", "futures"])
async def test_reject_live_instance_without_dry_run(market_key: str) -> None:
    """柜台未接真实 SDK，mode=live + dry_run=False 必须被拒绝（fail-closed）。"""
    model = MARKET_MODELS[market_key]["live"]
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(model.metadata.create_all)
    factory = async_sessionmaker(engine, expire_on_commit=False)

    async with factory() as db:
        with pytest.raises(CustomException, match="真实|SDK|柜台|dry"):
            await create_live(market_key, _params("live", False), db=db)


@pytest.mark.asyncio
async def test_allow_dry_run_and_paper_instances() -> None:
    """paper 实例与 dry_run 的 live 实例仍可创建（模拟验证场景）。"""
    market_key = "astock"
    model = MARKET_MODELS[market_key]["live"]
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(model.metadata.create_all)
    factory = async_sessionmaker(engine, expire_on_commit=False)

    async with factory() as db:
        paper = await create_live(market_key, _params("paper", True), db=db)
        live_dry = await create_live(market_key, _params("live", True), db=db)
        assert paper.mode == "paper" and live_dry.mode == "live" and live_dry.dry_run is True

