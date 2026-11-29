"""多市场密钥与持仓接口：按市场生成路由，权限码随市场区分。

工厂参数 ``perm_prefix`` 形如 ``module_quant`` / ``module_quant_astock`` / ``module_quant_futures``，
``market`` 为数据隔离字段（web3 / binance / astock / stock / futures）。
"""

from typing import Annotated  # 导入类型标注 | Import typing annotation

from fastapi import APIRouter, Depends, Query, Security  # 导入路由与依赖 | Import router and DI helpers
from fastapi.exceptions import RequestValidationError  # 导入请求校验异常（422）| Import validation error for 422
from sqlalchemy.ext.asyncio import AsyncSession  # 导入异步会话 | Import async session

from app.common.response import ResponseSchema, SuccessResponse  # 导入统一响应 | Import unified responses
from app.core.base_schema import AuthSchema  # 导入鉴权上下文 | Import auth context
from app.core.dependencies import AuthPermission, db_getter, db_getter_autocommit  # 导入权限与会话依赖 | Import permission and session dependencies
from app.core.exceptions import CustomException  # 导入业务异常（实盘持仓权限校验用）| Import CustomException for the live-position guard
from app.core.router_class import OperationLogRoute  # 导入操作日志路由类 | Import operation-log route class

from . import service  # 导入业务服务 | Import the service
from .model import MARKETS  # 导入市场常量 | Import market constants
from .schema import (  # 导入请求/响应模型 | Import schemas
    ExchangeAccountSnapshotOutSchema,
    ExchangeKeyCreateSchema,
    ExchangeKeyOutSchema,
    ExchangeKeyUpdateSchema,
    ExchangePositionCloseOutSchema,
    ExchangePositionCloseSchema,
    KeyTestOutSchema,
    KeyTestSchema,
    PositionCreateSchema,
    PositionOutSchema,
    PositionUpdateSchema,
)


def _check_broker(broker: str | None, expected: str, field: str = "broker") -> None:
    """校验柜台类型与所选市场一致，不一致按 422 报参数错误 | Reject a mismatched broker with 422."""
    if broker is not None and broker != expected:  # 仅在显式给出时校验 | Only validate when explicit
        raise RequestValidationError(  # 抛请求校验异常 | Raise a validation error
            [{"loc": ("body", field), "msg": f"该市场仅支持 broker={expected}", "type": "value_error"}]  # 错误明细 | Error detail
        )  # 异常抛出结束 | End of raise


def _user_id(auth: AuthSchema) -> int | None:
    """取当前登录用户 ID 用于审计，缺失时返回 None | Extract the current user id for audit."""
    return getattr(auth.user, "id", None)  # 读用户主键 | Read the user id


def build_router(market: str, perm_prefix: str, label: str, broker: str, path_prefix: str = "", supports_exchange_sync: bool = False) -> APIRouter:
    """为单个市场构建密钥与持仓路由 | Build credential and position routes for one market.

    参数:
    - market: 数据隔离字段（web3 / binance / astock / stock / futures）。
    - perm_prefix: 权限码前缀，决定 `module_<域>:key:query` 等完整权限码。
    - label: 接口摘要与标签中的中文显示名。
    - broker: 该市场允许的柜台类型，错配按 422 拒绝。
    - path_prefix: 路由子路径前缀，用于把多个市场挂到同一域下（如 `/web3`）。
    - supports_exchange_sync: 是否开放交易所实时账户拉取（demo/实盘持仓快照）。

    返回:
    - APIRouter: 已挂载密钥与持仓增删改查端点的路由。
    """
    if market not in MARKETS:  # 市场取值必须在白名单内 | Guard the market value
        raise ValueError(f"未知市场 {market}")  # 拒绝未知市场 | Reject unknown markets
    router = APIRouter(route_class=OperationLogRoute, prefix=path_prefix, tags=[f"量化-{label}-账户"])  # 构造路由（含可选子路径前缀）| Build the router with an optional path prefix

    @router.get("/keys", summary=f"查询{label}交易所密钥", response_model=ResponseSchema[list[ExchangeKeyOutSchema]])
    async def list_keys_controller(
        auth: Annotated[AuthSchema, Security(AuthPermission([f"{perm_prefix}:key:query"]))],
        db: Annotated[AsyncSession, Depends(db_getter)],
    ):
        """查询密钥列表（脱敏）| List masked credentials."""
        rows = await service.list_keys(db, market)  # 查列表 | Fetch rows
        return SuccessResponse(data=rows, msg="查询成功")  # 返回统一响应 | Unified response

    @router.post("/keys", summary=f"新增{label}交易所密钥", response_model=ResponseSchema[ExchangeKeyOutSchema])
    async def create_key_controller(
        body: ExchangeKeyCreateSchema,
        auth: Annotated[AuthSchema, Security(AuthPermission([f"{perm_prefix}:key:create"]))],
        db: Annotated[AsyncSession, Depends(db_getter_autocommit)],
    ):
        """新增密钥 | Create a credential."""
        _check_broker(body.broker, broker)  # 校验柜台类型 | Validate broker
        row = await service.create_key(db, market, body, _user_id(auth))  # 创建 | Create
        return SuccessResponse(data=row, msg="创建成功")  # 返回统一响应 | Unified response

    @router.patch("/keys/{key_id}", summary=f"更新{label}交易所密钥", response_model=ResponseSchema[ExchangeKeyOutSchema])
    async def update_key_controller(
        key_id: int,
        body: ExchangeKeyUpdateSchema,
        auth: Annotated[AuthSchema, Security(AuthPermission([f"{perm_prefix}:key:update"]))],
        db: Annotated[AsyncSession, Depends(db_getter_autocommit)],
    ):
        """更新密钥 | Update a credential."""
        _check_broker(body.broker, broker)  # 校验柜台类型 | Validate broker
        row = await service.update_key(db, market, key_id, body, _user_id(auth))  # 更新 | Update
        return SuccessResponse(data=row, msg="更新成功")  # 返回统一响应 | Unified response

    @router.delete("/keys/{key_id}", summary=f"删除{label}交易所密钥", response_model=ResponseSchema[dict])
    async def delete_key_controller(
        key_id: int,
        auth: Annotated[AuthSchema, Security(AuthPermission([f"{perm_prefix}:key:delete"]))],
        db: Annotated[AsyncSession, Depends(db_getter_autocommit)],
    ):
        """删除密钥 | Delete a credential."""
        await service.delete_key(db, market, key_id)  # 删除 | Delete
        return SuccessResponse(data={"id": key_id}, msg="删除成功")  # 返回统一响应 | Unified response

    @router.post("/keys/test", summary=f"测试{label}密钥连通性", response_model=ResponseSchema[KeyTestOutSchema])
    async def test_key_controller(
        body: KeyTestSchema,
        auth: Annotated[AuthSchema, Security(AuthPermission([f"{perm_prefix}:key:query"]))],
        db: Annotated[AsyncSession, Depends(db_getter)],
    ):
        """测试密钥连通性：支持表单明文（保存前）或已保存的 key_id | Test a credential before saving, or a stored one by id."""
        result = await service.test_exchange_key(db, market, body)  # 探测 demo 与实盘 | Probe demo and live
        return SuccessResponse(data=result, msg="测试完成")  # 返回统一响应 | Unified response

    @router.get("/positions", summary=f"查询{label}持仓", response_model=ResponseSchema[list[PositionOutSchema]])
    async def list_positions_controller(
        auth: Annotated[AuthSchema, Security(AuthPermission([f"{perm_prefix}:position:query"]))],
        db: Annotated[AsyncSession, Depends(db_getter)],
    ):
        """查询持仓列表 | List positions."""
        rows = await service.list_positions(db, market)  # 查列表 | Fetch rows
        return SuccessResponse(data=rows, msg="查询成功")  # 返回统一响应 | Unified response

    @router.post("/positions", summary=f"新增{label}持仓", response_model=ResponseSchema[PositionOutSchema])
    async def create_position_controller(
        body: PositionCreateSchema,
        auth: Annotated[AuthSchema, Security(AuthPermission([f"{perm_prefix}:position:create"]))],
        db: Annotated[AsyncSession, Depends(db_getter_autocommit)],
    ):
        """新增持仓 | Create a position."""
        row = await service.create_position(db, market, body, _user_id(auth))  # 创建 | Create
        return SuccessResponse(data=row, msg="创建成功")  # 返回统一响应 | Unified response

    @router.patch("/positions/{position_id}", summary=f"更新{label}持仓", response_model=ResponseSchema[PositionOutSchema])
    async def update_position_controller(
        position_id: int,
        body: PositionUpdateSchema,
        auth: Annotated[AuthSchema, Security(AuthPermission([f"{perm_prefix}:position:update"]))],
        db: Annotated[AsyncSession, Depends(db_getter_autocommit)],
    ):
        """更新持仓 | Update a position."""
        row = await service.update_position(db, market, position_id, body, _user_id(auth))  # 更新 | Update
        return SuccessResponse(data=row, msg="更新成功")  # 返回统一响应 | Unified response

    @router.delete("/positions/{position_id}", summary=f"删除{label}持仓", response_model=ResponseSchema[dict])
    async def delete_position_controller(
        position_id: int,
        auth: Annotated[AuthSchema, Security(AuthPermission([f"{perm_prefix}:position:delete"]))],
        db: Annotated[AsyncSession, Depends(db_getter_autocommit)],
    ):
        """删除持仓 | Delete a position."""
        await service.delete_position(db, market, position_id)  # 删除 | Delete
        return SuccessResponse(data={"id": position_id}, msg="删除成功")  # 返回统一响应 | Unified response

    if supports_exchange_sync:  # 仅接入了交易所账户的市场开放 | Only markets wired to the exchange
        @router.post("/exchange-position/close", summary=f"逐仓平掉{label}交易所合约持仓", response_model=ResponseSchema[ExchangePositionCloseOutSchema])
        async def close_exchange_position_controller(
            body: ExchangePositionCloseSchema,
            auth: Annotated[AuthSchema, Security(AuthPermission([f"{perm_prefix}:position:query"]))],
            db: Annotated[AsyncSession, Depends(db_getter_autocommit)],
        ):
            """逐仓平掉一个币安 U 本位合约持仓（真实资金，需二次确认）。

            用途 | Purpose:
                持仓快照页每行的「平仓」按钮入口。服务端重新读取真实持仓数量，
                用 reduceOnly 市价单平仓，避免过期快照导致超平或误开反向仓。
            """
            # 实盘平仓需要额外权限（与读取实盘持仓同口径）：env 只是请求体字段，
            # 若不校验，仅有 paper 权限的用户可传 env=live 平掉真实持仓。
            if body.env == "live":  # 实盘环境 | Live environment
                user = getattr(auth, "user", None)  # 当前用户 | Current user
                is_super = bool(getattr(user, "is_superuser", False))  # 是否超管 | Superuser?
                perms = set(getattr(auth, "permissions", None) or getattr(user, "permissions", None) or ())  # 权限集合 | Permission set
                if not is_super and f"{perm_prefix}:position:live" not in perms and "*:*:*" not in perms:  # 缺少实盘权限 | Missing live permission
                    raise CustomException(msg=f"实盘平仓需要额外权限：{perm_prefix}:position:live")  # 拒绝 | Deny
            result = await service.close_exchange_position(
                db, market, body.env, body.symbol, body.side, body.key_id
            )  # 委托服务平仓 | Delegate close
            return SuccessResponse(data=result, msg="平仓完成")  # 返回统一响应 | Unified response

        @router.get("/exchange-keys", summary=f"查询{label}持仓快照可选密钥", response_model=ResponseSchema[list[ExchangeKeyOutSchema]])
        async def list_snapshot_keys_controller(
            auth: Annotated[AuthSchema, Security(AuthPermission([f"{perm_prefix}:key:query"]))],
            db: Annotated[AsyncSession, Depends(db_getter)],
            env: Annotated[str, Query(pattern="^(paper|live)$", description="环境：paper-模拟盘，live-实盘")] = "paper",
        ):
            """列出持仓快照可选的密钥（binance 兄弟市场互通，按 env 过滤）。

            用途 | Purpose:
                供前端「自动选择密钥」下拉框使用，列出本市场与 binance 兄弟市场、
                指定环境且已填全的启用密钥，避免用户在「账户管理 → 币安」加的密钥
                在 web3 持仓页下拉框里看不到。
            """
            rows = await service.list_snapshot_keys(db, market, env)  # 查可用密钥 | Fetch usable keys
            return SuccessResponse(data=rows, msg="查询成功")  # 返回统一响应 | Unified response

        @router.get("/exchange-positions", summary=f"拉取{label}交易所持仓快照", response_model=ResponseSchema[ExchangeAccountSnapshotOutSchema])
        async def exchange_positions_controller(
            auth: Annotated[AuthSchema, Security(AuthPermission([f"{perm_prefix}:position:query"]))],
            db: Annotated[AsyncSession, Depends(db_getter)],
            env: Annotated[str, Query(description="环境：paper-模拟盘（demo-api/demo-fapi.binance.com），live-实盘（api/fapi.binance.com）")] = "paper",
            key_id: Annotated[int | None, Query(description="指定密钥 ID；不传时按 env 自动挑选启用的币安密钥")] = None,
        ):
            """从交易所拉取真实余额与合约持仓（demo / 实盘）| Fetch real balances and futures positions."""
            # 实盘持仓需要额外权限（审计 M20）：env 只是查询参数，若不额外校验，
            # 只有"看模拟盘持仓"权限的用户传 env=live 就能读取实盘账户余额与持仓。
            # Reading live positions requires an extra permission (audit M20): env is just a query
            # parameter, so without this check a paper-only viewer could read the live account.
            if env == "live":  # 实盘环境 | Live environment
                user = getattr(auth, "user", None)  # 当前用户 | Current user
                is_super = bool(getattr(user, "is_superuser", False))  # 是否超管 | Superuser?
                perms = set(getattr(auth, "permissions", None) or getattr(user, "permissions", None) or ())  # 权限集合 | Permission set
                if not is_super and f"{perm_prefix}:position:live" not in perms and "*:*:*" not in perms:  # 缺少实盘持仓权限 | Missing the live-position permission
                    raise CustomException(msg=f"读取实盘持仓需要额外权限：{perm_prefix}:position:live")  # 拒绝 | Deny
            snapshot = await service.fetch_exchange_positions(db, market, env, key_id)  # 拉取快照 | Fetch the snapshot
            return SuccessResponse(data=snapshot, msg="查询成功")  # 返回统一响应 | Unified response

    return router  # 返回构造好的路由 | Return the router
