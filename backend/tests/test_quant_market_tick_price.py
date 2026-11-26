"""A股/期货 tick 成交价口径对齐测试。

背景：quant_market 的 run_tick 从 CSV 加载完整历史（末根已收盘），但不传 execution_price，
导致 run_tick 走 REST 路径判定 stale_bar=True → 只跑风控、不产生任何新信号。
修复：把解析出的 price 作为 execution_price 传入，走事件驱动路径，策略正常交易。
"""

from datetime import datetime, timedelta

import pytest

from app.modules.quant.strategy.api import Candle


def _candles() -> list[Candle]:
    """已收盘的确定性 K 线（末根已收盘，模拟 CSV 历史数据）。"""
    base = datetime(2020, 1, 1)
    return [
        Candle((base + timedelta(days=i)).isoformat(), 100.0, 102.0, 98.0, 100.0, 1000)
        for i in range(30)
    ]


@pytest.mark.asyncio
async def test_tick_passes_execution_price_for_csv_data(monkeypatch) -> None:
    """用 CSV（末根已收盘）跑 tick 时应传 execution_price，避免被判 stale 跳过交易。"""
    from app.modules.quant.execution import runner as runner_module
    from app.modules.quant.execution.runner import TickResult
    from app.modules.quant_market import service as market_service

    captured: dict = {}

    async def fake_engine(**kwargs):
        captured.update(kwargs)
        return TickResult(
            mode=kwargs.get("mode", "paper"),
            symbol="600519.SH",
            interval="1d",
            strategy="SmaCrossStrategy",
            price=1500.0,
            equity=10000.0,
            cash=10000.0,
            position={},
        )

    # engine_run_tick 是 service.py 内的局部导入，patch 源模块的 run_tick
    monkeypatch.setattr(runner_module, "run_tick", fake_engine)
    # 让 load_candles 返回已收盘数据
    monkeypatch.setattr(market_service, "load_candles", lambda _p: _candles())

    market_key = "astock"
    live_model = market_service.MARKET_MODELS[market_key]["live"]
    from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(live_model.metadata.create_all)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    async with factory() as db:
        obj = live_model(
            name="csv-tick", mode="paper", strategy_name="SmaCrossStrategy",
            symbol="600519.SH", interval="1d", initial_cash=10000.0,
            fee_rate=0.001, slippage=0.0, dry_run=True, allow_short=False,
            status=0, account={},
        )
        db.add(obj)
        await db.commit()
        await db.refresh(obj)
        # 用一个存在的 CSV 路径触发 load_candles（已被 mock）
        from app.modules.quant_market.schema import MarketTickSchema

        await market_service.run_tick(
            market_key, obj.id, MarketTickSchema(candles_file="dummy.csv", price=1500.0), db=db
        )

    assert captured.get("execution_price") == 1500.0, (
        "CSV 已收盘数据应传 execution_price 走事件驱动路径，避免 stale_bar 跳过交易"
    )
