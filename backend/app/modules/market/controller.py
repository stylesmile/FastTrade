"""行情域接口：自选股管理与标的检索 | Market domain endpoints: watchlist and symbol lookup.

为「行情 > AI 分析」页面提供后端：自选股按用户隔离的增删查，
以及内置热门标的 / 关键词检索。权限码统一 ``module_market:*``。
Backs the Market > AI Analysis page: per-user watchlist CRUD plus built-in
hot-symbol and keyword search. Permission codes use ``module_market:*``.
"""

from typing import Annotated  # 导入类型标注 | Import typing annotation

from fastapi import APIRouter, Depends, Path, Query, Security  # 导入路由与依赖 | Import router and DI helpers
from sqlalchemy.ext.asyncio import AsyncSession  # 导入异步会话 | Import async session

from app.common.response import ResponseSchema, SuccessResponse  # 导入统一响应 | Import unified responses
from app.core.base_schema import AuthSchema  # 导入鉴权上下文 | Import auth context
from app.core.dependencies import AuthPermission, db_getter, db_getter_autocommit  # 导入权限与会话依赖 | Import permission and session dependencies
from app.core.router_class import OperationLogRoute  # 导入操作日志路由类 | Import operation-log route class

from . import news as news_service  # 导入新闻服务 | Import the news service
from . import service  # 导入业务服务 | Import the service
from .schema import NewsItemSchema, SymbolOutSchema, WatchlistCreateSchema, WatchlistOutSchema  # 导入请求/响应模型 | Import schemas

MarketRouter = APIRouter(route_class=OperationLogRoute, tags=["行情管理"])  # 行情域路由 | Market domain router


def _user_id(auth: AuthSchema) -> int:
    """取当前登录用户 ID；缺失时按 400 拒绝 | Extract the current user id, rejecting when missing."""
    user_id = getattr(auth.user, "id", None)  # 读用户主键 | Read the user id
    if user_id is None:  # 未携带用户身份 | No user identity
        from app.common.enums import RET  # 延迟导入业务码 | Lazy-import business codes
        from app.core.exceptions import CustomException  # 延迟导入业务异常 | Lazy-import domain error

        raise CustomException(msg="缺少用户身份", code=RET.BAD_REQUEST.code)  # 抛业务异常 | Raise domain error
    return user_id  # 返回用户 ID | Return the user id


@MarketRouter.get("/watchlist", summary="查询我的自选股", response_model=ResponseSchema[list[WatchlistOutSchema]])
async def list_watchlist_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(["module_market:ai:query"]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
):
    """查询当前用户的自选股列表 | List the current user's watchlist.

    参数 / Parameters:
        - auth: 当前登录用户上下文 | Current auth context.
        - db: 异步数据库会话 | The async database session.

    返回 / Returns:
        统一响应信封，data 为自选股响应列表 | Envelope with watchlist responses in data.
    """
    rows = await service.list_watchlist(db, _user_id(auth))  # 查询自选股 | Query the watchlist
    return SuccessResponse(data=rows, msg="查询成功")  # 返回成功响应 | Return success


@MarketRouter.post("/watchlist", summary="添加自选股", response_model=ResponseSchema[WatchlistOutSchema])
async def add_watchlist_controller(
    data: WatchlistCreateSchema,
    auth: Annotated[AuthSchema, Security(AuthPermission(["module_market:watchlist:create"]))],
    db: Annotated[AsyncSession, Depends(db_getter_autocommit)],
):
    """添加自选股（同用户同市场同代码幂等）| Add a watchlist entry (idempotent).

    参数 / Parameters:
        - data: market / symbol / name | Create payload.
        - auth: 当前登录用户上下文 | Current auth context.
        - db: 异步数据库会话 | The async database session.

    返回 / Returns:
        统一响应信封，data 为自选股响应 | Envelope with the watchlist response in data.
    """
    row = await service.add_watchlist(db, _user_id(auth), data)  # 新增（幂等）| Add idempotently
    return SuccessResponse(data=row, msg="添加成功")  # 返回成功响应 | Return success


@MarketRouter.delete("/watchlist/{watchlist_id}", summary="删除自选股", response_model=ResponseSchema[dict])
async def remove_watchlist_controller(
    watchlist_id: int,
    auth: Annotated[AuthSchema, Security(AuthPermission(["module_market:watchlist:delete"]))],
    db: Annotated[AsyncSession, Depends(db_getter_autocommit)],
):
    """删除自选股（仅本人记录）| Remove a watchlist entry (owner only).

    参数 / Parameters:
        - watchlist_id: 自选股主键 | Watchlist row id.
        - auth: 当前登录用户上下文 | Current auth context.
        - db: 异步数据库会话 | The async database session.

    返回 / Returns:
        统一响应信封，data 为空对象 | Envelope with an empty object in data.
    """
    await service.remove_watchlist(db, _user_id(auth), watchlist_id)  # 删除 | Remove
    return SuccessResponse(data={}, msg="删除成功")  # 返回成功响应 | Return success


@MarketRouter.get("/symbols/hot", summary="查询热门标的", response_model=ResponseSchema[list[SymbolOutSchema]])
async def hot_symbols_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(["module_market:ai:query"]))],
    market: Annotated[str, Query(min_length=1, description="市场：us_stock/crypto/forex/futures/hk_stock/astock")],
    limit: Annotated[int, Query(ge=1, le=50, description="最多返回条数")] = 10,
):
    """查询指定市场的热门标的 | Hot symbols for a market.

    参数 / Parameters:
        - auth: 当前登录用户上下文 | Current auth context.
        - market: 市场取值 | Market key.
        - limit: 最多返回条数 | Maximum rows.

    返回 / Returns:
        统一响应信封，data 为标的列表 | Envelope with symbol dicts in data.
    """
    rows = service.hot_symbols(market, limit=limit)  # 查询热门标的 | Query hot symbols
    return SuccessResponse(data=[SymbolOutSchema(**row) for row in rows], msg="查询成功")  # 返回成功响应 | Return success


@MarketRouter.get("/symbols/search", summary="检索标的", response_model=ResponseSchema[list[SymbolOutSchema]])
async def search_symbols_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(["module_market:ai:query"]))],
    market: Annotated[str, Query(min_length=1, description="市场：us_stock/crypto/forex/futures/hk_stock/astock")],
    keyword: Annotated[str, Query(max_length=64, description="关键词，命中代码或名称")] = "",
    limit: Annotated[int, Query(ge=1, le=50, description="最多返回条数")] = 20,
):
    """按关键词检索标的（精确代码优先）| Search symbols by keyword (exact code first).

    参数 / Parameters:
        - auth: 当前登录用户上下文 | Current auth context.
        - market: 市场取值 | Market key.
        - keyword: 关键词 | Keyword.
        - limit: 最多返回条数 | Maximum rows.

    返回 / Returns:
        统一响应信封，data 为标的列表 | Envelope with symbol dicts in data.
    """
    rows = service.search_symbols(market, keyword, limit=limit)  # 检索标的 | Search symbols
    return SuccessResponse(data=[SymbolOutSchema(**row) for row in rows], msg="查询成功")  # 返回成功响应 | Return success


@MarketRouter.get("/news/{category}", summary="查询 Web3 新闻", response_model=ResponseSchema[list[NewsItemSchema]])
async def list_news_controller(
    category: Annotated[str, Path(pattern="^(web3|btc|eth)$", description="新闻分类：web3 / btc / eth")],
    auth: Annotated[AuthSchema, Security(AuthPermission(["module_market:ai:query"]))],
):
    """查询 Web3 / BTC / ETH 新闻（服务端 RSS 代理 + 缓存）| List Web3 news via server-side RSS proxy.

    参数 / Parameters:
        - category: 新闻分类，只允许 web3 / btc / eth | News category, one of web3 / btc / eth.
        - auth: 当前登录用户上下文 | Current auth context.

    返回 / Returns:
        统一响应信封，data 为新闻条目列表 | Envelope with a list of news items in data.
    """
    items = news_service.get_news(category)  # 查询并缓存 | Fetch with cache
    return SuccessResponse(data=[NewsItemSchema(**item) for item in items], msg="查询成功")  # 返回成功响应 | Return success
