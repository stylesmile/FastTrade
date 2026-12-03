"""A股/期货量化接口：数据集、K线、回测、模拟盘/实盘。

通过工厂函数为两个市场各生成一个 APIRouter，业务逻辑在 service 中按 market key
复用。权限标识按市场区分：module_quant_astock:* / module_quant_futures:*
"""

from typing import Annotated

from fastapi import APIRouter, Depends, Query, Security
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.response import ResponseSchema, SuccessResponse
from app.core.base_schema import AuthSchema
from app.core.dependencies import AuthPermission, db_getter, db_getter_autocommit
from app.core.exceptions import CustomException
from app.core.router_class import OperationLogRoute

from . import service
from .model import MARKET_MODELS
from .schema import (
    MarketBacktestCreateSchema,
    MarketBacktestOutSchema,
    MarketCandlesOutSchema,
    MarketDatasetOutSchema,
    MarketImportSchema,
    MarketLiveCreateSchema,
    MarketLiveOutSchema,
    MarketLocalFileSchema,
    MarketTickSchema,
)


def _serializer(schema_type):
    """把 ORM 对象转换为响应模型（日期字段转 ISO 字符串）。"""
    def convert(obj):
        data = {c.name: getattr(obj, c.name, None) for c in obj.__table__.columns}
        for key, value in list(data.items()):
            if hasattr(value, "isoformat"):
                data[key] = value.isoformat()
        return schema_type(**data)
    return convert


def build_router(market_key: str, label: str) -> APIRouter:
    """为指定市场构建路由。"""
    perm = f"module_quant_{market_key}"
    router = APIRouter(
        route_class=OperationLogRoute,
        tags=[f"量化-{label}"],
    )
    ds_out = _serializer(MarketDatasetOutSchema)
    bt_out = _serializer(MarketBacktestOutSchema)
    live_out = _serializer(MarketLiveOutSchema)

    @router.get("/datasets", summary=f"查询{label}数据集", response_model=ResponseSchema[list[MarketDatasetOutSchema]])
    async def list_datasets_controller(
        auth: Annotated[AuthSchema, Security(AuthPermission([f"{perm}:data:query"]))],
        db: Annotated[AsyncSession, Depends(db_getter)],
        limit: Annotated[int, Query(ge=1, le=500)] = 100,
    ):
        rows = await service.list_datasets(market_key, db, limit=limit)
        return SuccessResponse(data=[ds_out(item) for item in rows], msg="查询成功")

    @router.get("/files", summary=f"查询可导入的{label}本地 CSV", response_model=ResponseSchema[list[MarketLocalFileSchema]])
    async def files_controller(
        auth: Annotated[AuthSchema, Security(AuthPermission([f"{perm}:data:query"]))],
    ):
        result = service.list_local_csv_files(market_key)
        return SuccessResponse(data=[MarketLocalFileSchema.model_validate(item) for item in result], msg="查询成功")

    @router.post("/import", summary=f"导入{label}本地 CSV", response_model=ResponseSchema[dict])
    async def import_controller(
        data: MarketImportSchema,
        auth: Annotated[AuthSchema, Security(AuthPermission([f"{perm}:data:import"]))],
        db: Annotated[AsyncSession, Depends(db_getter_autocommit)],
    ):
        # service.import_dataset 内部自行 commit + refresh，须用无外层 begin() 的会话。
        result = await service.import_dataset(market_key, data, db=db, auth=auth)
        return SuccessResponse(data=result, msg="导入完成")

    @router.get("/candles/{dataset_id}", summary=f"查询{label}K线", response_model=ResponseSchema[MarketCandlesOutSchema])
    async def candles_controller(
        dataset_id: int,
        auth: Annotated[AuthSchema, Security(AuthPermission([f"{perm}:data:query"]))],
        db: Annotated[AsyncSession, Depends(db_getter)],
        limit: Annotated[int, Query(ge=1, le=20000)] = 2000,
    ):
        result = await service.read_candles(market_key, db, dataset_id, limit=limit)
        return SuccessResponse(data=MarketCandlesOutSchema(**result), msg="查询成功")

    @router.post("/backtest", summary=f"执行{label}回测", response_model=ResponseSchema[MarketBacktestOutSchema])
    async def backtest_controller(
        data: MarketBacktestCreateSchema,
        auth: Annotated[AuthSchema, Security(AuthPermission([f"{perm}:backtest:query"]))],
        db: Annotated[AsyncSession, Depends(db_getter_autocommit)],
    ):
        # 使用不带外层 begin() 的会话：create_backtest 内部需自行 commit + refresh 分步落库。
        obj = await service.create_backtest(market_key, data, db=db, auth=auth)
        return SuccessResponse(data=bt_out(obj), msg="回测完成")

    @router.get("/backtests", summary=f"查询{label}回测记录", response_model=ResponseSchema[list[MarketBacktestOutSchema]])
    async def backtests_controller(
        auth: Annotated[AuthSchema, Security(AuthPermission([f"{perm}:backtest:query"]))],
        db: Annotated[AsyncSession, Depends(db_getter)],
        limit: Annotated[int, Query(ge=1, le=500)] = 100,
    ):
        rows = await service.list_backtests(market_key, db, limit=limit)
        return SuccessResponse(data=[bt_out(item) for item in rows], msg="查询成功")

    @router.delete("/backtest/{backtest_id}", summary=f"删除{label}回测记录", response_model=ResponseSchema[None])
    async def delete_backtest_controller(
        backtest_id: int,
        auth: Annotated[AuthSchema, Security(AuthPermission([f"{perm}:backtest:delete"]))],
        db: Annotated[AsyncSession, Depends(db_getter_autocommit)],
    ):
        # service.delete_backtest 内部自行 commit，使用不带外层 begin() 的会话。
        await service.delete_backtest(market_key, db, backtest_id)
        return SuccessResponse(msg="删除成功")

    # 三市场 paper/live 页面共用这些端点（审计 U3）：同时接受 paper 与 live 权限码，
    # 否则只被分配 paper 页菜单权限的用户进入模拟盘页后，列表/创建/运行一次全部 403。
    # Both paper and live page permissions are accepted since the endpoints are shared.
    live_perms = [f"{perm}:live:query", f"{perm}:paper:query"]

    @router.post("/live", summary=f"创建{label}实时策略实例", response_model=ResponseSchema[MarketLiveOutSchema])
    async def create_live_controller(
        data: MarketLiveCreateSchema,
        auth: Annotated[AuthSchema, Security(AuthPermission(live_perms))],
        db: Annotated[AsyncSession, Depends(db_getter_autocommit)],
    ):
        # service.create_live 内部自行 commit + refresh，须用不带外层 begin() 的会话。
        obj = await service.create_live(market_key, data, db=db, auth=auth)
        return SuccessResponse(data=live_out(obj), msg="创建成功")

    @router.get("/live", summary=f"查询{label}实时策略实例", response_model=ResponseSchema[list[MarketLiveOutSchema]])
    async def list_live_controller(
        auth: Annotated[AuthSchema, Security(AuthPermission(live_perms))],
        db: Annotated[AsyncSession, Depends(db_getter)],
        limit: Annotated[int, Query(ge=1, le=500)] = 100,
    ):
        rows = await service.list_live(market_key, db, limit=limit)
        return SuccessResponse(data=[live_out(item) for item in rows], msg="查询成功")

    @router.post("/live/{strategy_id}/tick", summary=f"运行一次{label}tick", response_model=ResponseSchema[MarketLiveOutSchema])
    async def tick_controller(
        strategy_id: int,
        data: MarketTickSchema,
        auth: Annotated[AuthSchema, Security(AuthPermission(live_perms))],
        db: Annotated[AsyncSession, Depends(db_getter_autocommit)],
    ):
        # 按模式校验权限（与 web3 一致）：驱动 live 实例需要 live 权限，
        # 仅持有 paper 权限的用户不能操作 live 实例，避免权限错位越权。
        obj_row = await db.get(MARKET_MODELS[market_key]["live"], strategy_id)  # 取实例判断 mode
        if obj_row is None or obj_row.is_deleted:  # 实例不存在 | Instance missing
            raise CustomException(msg="实时策略实例不存在")
        user = getattr(auth, "user", None)  # 当前用户 | Current user
        if obj_row.mode == "live" and user is not None and not bool(getattr(user, "is_superuser", False)):
            perms = set(getattr(auth, "permissions", None) or getattr(user, "permissions", None) or ())
            if f"{perm}:live:query" not in perms and "*:*:*" not in perms:
                raise CustomException(msg=f"无权限对 live 实例执行 tick（需要 {perm}:live:query）")
        # service.run_tick 内部自行 commit + refresh，须用不带外层 begin() 的会话。
        obj = await service.run_tick(market_key, strategy_id, data, db=db)
        return SuccessResponse(data=live_out(obj), msg="tick 完成")

    return router


AStockRouter = build_router("astock", "A股")
FuturesRouter = build_router("futures", "期货")
