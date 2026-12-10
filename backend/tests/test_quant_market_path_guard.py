"""A股/期货数据集路径白名单测试（P0）。

背景：quant_market.service 的 read_candles / create_backtest 直接把
``obj.file_path`` 拼成 ``PROJECT_ROOT / path``，没有像 web3 的
resolve_dataset_csv 那样校验白名单。若 DB 中被手工写入绝对路径或含 `..`
的相对路径，图表/回测就能读取项目内任意 CSV。本测试锁定：
- 读取路径解析函数必须拒绝白名单外路径（绝对路径与相对穿越）；
- 合法的项目相对路径（数据目录）必须正常解析；
- read_candles / create_backtest 均走同一白名单解析（不得绕过）。
"""

import pytest

from app.config.path_conf import PROJECT_ROOT, QUANT_ASTOCK_DIR
from app.core.exceptions import CustomException
from app.modules.quant_market import service as market_service
from app.modules.quant_market.schema import MarketBacktestCreateSchema


def test_resolve_dataset_csv_rejects_absolute_outside_allowed_dirs() -> None:
    """白名单函数必须拒绝允许目录外的绝对路径。"""
    outside = QUANT_ASTOCK_DIR.parent.parent / "evil.csv"  # user_data/data 之外的绝对路径
    with pytest.raises(CustomException, match="允许目录"):
        market_service._resolve_dataset_csv(str(outside))


def test_resolve_dataset_csv_rejects_relative_traversal() -> None:
    """相对路径穿越到允许目录外同样被拒绝。"""
    with pytest.raises(CustomException, match="允许目录"):
        market_service._resolve_dataset_csv("user_data/data/astock/../../evil.csv")


def test_resolve_dataset_csv_accepts_relative_path_in_data_dir() -> None:
    """允许目录内的相对路径应解析为绝对路径。"""
    csv = QUANT_ASTOCK_DIR / "_path_guard_probe.csv"
    csv.parent.mkdir(parents=True, exist_ok=True)
    csv.write_text("date,open,high,low,close,volume\n", encoding="utf-8")
    try:
        rel = str(csv.relative_to(PROJECT_ROOT))
        assert market_service._resolve_dataset_csv(rel) == csv.resolve()
    finally:
        csv.unlink(missing_ok=True)


@pytest.mark.asyncio
async def test_read_candles_rejects_outside_path(monkeypatch) -> None:
    """read_candles 必须走白名单解析，不能读取允许目录外的 CSV。"""
    outside = PROJECT_ROOT / "user_data" / "evil.csv"
    outside.parent.mkdir(parents=True, exist_ok=True)
    outside.write_text("date,open,high,low,close,volume\n", encoding="utf-8")

    class _FakeDataset:
        """仅提供读取所需字段的最小数据集桩。"""

        id = 1
        name = "evil"
        symbol = "600519.SH"
        interval = "1d"
        file_path = str(outside)

    async def fake_get_dataset(*args, **kwargs):
        """绕开数据库，返回构造的数据集桩。"""
        return _FakeDataset()

    monkeypatch.setattr(market_service, "get_dataset", fake_get_dataset)

    with pytest.raises(CustomException):
        await market_service.read_candles("astock", object(), 1)
    outside.unlink(missing_ok=True)


@pytest.mark.asyncio
async def test_create_backtest_rejects_outside_path(monkeypatch) -> None:
    """create_backtest 必须走白名单解析，不能对允许目录外的 CSV 发起回测。"""
    outside = PROJECT_ROOT / "user_data" / "evil_bt.csv"
    outside.parent.mkdir(parents=True, exist_ok=True)
    outside.write_text("date,open,high,low,close,volume\n", encoding="utf-8")

    class _FakeDataset:
        """仅提供回测所需字段的数据集桩。"""

        id = 2
        name = "evil-bt"
        symbol = "600519.SH"
        interval = "1d"
        file_path = str(outside)

    async def fake_get_dataset(*args, **kwargs):
        """绕开数据库，返回构造的数据集桩。"""
        return _FakeDataset()

    monkeypatch.setattr(market_service, "get_dataset", fake_get_dataset)
    params = MarketBacktestCreateSchema(dataset_id=2, strategy_name="SmaCrossStrategy")

    # create_backtest 在创建 ORM 记录时才访问 db，用内存库会话满足写库前置条件
    from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    model = market_service.MARKET_MODELS["astock"]["backtest"]
    async with engine.begin() as conn:
        await conn.run_sync(model.metadata.create_all)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    async with factory() as db:
        with pytest.raises(CustomException):
            await market_service.create_backtest("astock", params, db=db)
    await engine.dispose()
    outside.unlink(missing_ok=True)


@pytest.mark.asyncio
async def test_run_tick_rejects_outside_dataset_path(monkeypatch) -> None:
    """run_tick 自动选取数据集时，也应走白名单，禁止读取目录外 CSV。"""
    from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

    from app.modules.quant_market.schema import MarketTickSchema

    outside = PROJECT_ROOT / "user_data" / "evil_tick.csv"
    outside.parent.mkdir(parents=True, exist_ok=True)
    outside.write_text("date,open,high,low,close,volume\n", encoding="utf-8")

    def fake_load_candles(path):
        """记录是否被调用（不应被调用）。"""
        raise AssertionError(f"不应加载越界路径: {path}")

    monkeypatch.setattr(market_service, "load_candles", fake_load_candles)

    # 用内存库构造 live 实例与一条越界路径的数据集记录
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    live_model = market_service.MARKET_MODELS["astock"]["live"]
    dataset_model = market_service.MARKET_MODELS["astock"]["dataset"]
    async with engine.begin() as conn:
        await conn.run_sync(live_model.metadata.create_all)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    async with factory() as db:
        live = live_model(
            name="guard-live", mode="paper", strategy_name="SmaCrossStrategy",
            symbol="600519.SH", interval="1d", initial_cash=10000.0,
            fee_rate=0.001, slippage=0.0, dry_run=True, allow_short=False,
            status=0, account={},
        )
        ds = dataset_model(
            name="evil-tick-ds", symbol="600519.SH", interval="1d",
            source="local", file_path=str(outside), row_count=1,
        )
        db.add(live)
        db.add(ds)
        await db.commit()
        await db.refresh(live)
        with pytest.raises(CustomException):
            await market_service.run_tick("astock", live.id, MarketTickSchema(price=1500.0), db=db)
    await engine.dispose()
    outside.unlink(missing_ok=True)
