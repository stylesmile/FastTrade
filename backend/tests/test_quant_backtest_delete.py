"""回测记录软删除的单元测试（web3 / A股 / 期货三市场）。

覆盖契约：
- delete_backtest 将记录标记为软删除，list/get 不再可见；
- 删除不存在的记录抛出业务异常；
- 幂等性由调用方保证（二次删除抛异常，符合项目 get_* 的既有语义）。
"""

import pytest
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.core.exceptions import CustomException
from app.modules.quant.model import QuantBacktestModel
from app.modules.quant_market.model import MARKET_MODELS


@pytest.mark.asyncio
async def test_web3_delete_backtest_soft_deletes() -> None:
    """web3 软删除回测记录后，列表与详情均不可见。"""
    from app.modules.quant.backtest.service import delete_backtest, get_backtest, list_backtests

    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(QuantBacktestModel.metadata.create_all)
    factory = async_sessionmaker(engine, expire_on_commit=False)

    async with factory() as db:
        obj = QuantBacktestModel(
            name="bt", strategy_name="SmaCrossStrategy", symbol="BTCUSDT", interval="1h", status=1
        )
        db.add(obj)
        await db.commit()
        backtest_id = obj.id

    async with factory() as db:
        await delete_backtest(db, backtest_id)
        assert [item.id for item in await list_backtests(db)] == []
        with pytest.raises(CustomException):
            await get_backtest(db, backtest_id)


@pytest.mark.asyncio
@pytest.mark.parametrize("market_key", ["astock", "futures"])
async def test_market_delete_backtest_soft_deletes(market_key: str) -> None:
    """A股/期货软删除回测记录后，列表不可见且二次删除抛异常。"""
    from app.modules.quant_market.service import delete_backtest, list_backtests

    model = MARKET_MODELS[market_key]["backtest"]
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(model.metadata.create_all)
    factory = async_sessionmaker(engine, expire_on_commit=False)

    async with factory() as db:
        obj = model(name="bt", strategy_name="SmaCrossStrategy", symbol="600519.SH", interval="1d", status=1)
        db.add(obj)
        await db.commit()
        backtest_id = obj.id

    async with factory() as db:
        await delete_backtest(market_key, db, backtest_id)
        assert [item.id for item in await list_backtests(market_key, db)] == []
        with pytest.raises(CustomException):
            await delete_backtest(market_key, db, backtest_id)
