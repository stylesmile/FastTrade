"""行情域业务服务：自选股 CRUD 与标的检索 | Market domain services: watchlist CRUD and symbol lookup.

自选股严格按 ``user_id`` 隔离；同一用户同市场同代码重复添加幂等返回已有记录。
标的检索走内置种子（symbol_seed），不依赖外部行情源。
The watchlist is strictly isolated per ``user_id``; repeated adds for the same
user/market/symbol are idempotent. Symbol lookup uses the built-in seed only.
"""

from sqlalchemy import select  # 导入查询构造器 | Import query builder
from sqlalchemy.ext.asyncio import AsyncSession  # 导入异步会话 | Import async session

from app.common.enums import RET  # 导入业务码 | Import business codes
from app.core.exceptions import CustomException  # 导入业务异常 | Import domain exception

from .model import MARKETS, MarketWatchlistModel  # 导入市场白名单与自选股模型 | Import market whitelist and watchlist model
from .schema import WatchlistCreateSchema, WatchlistOutSchema  # 导入请求/响应模型 | Import request/response schemas
from .symbol_seed import hot_symbols as seed_hot_symbols  # 导入种子热门标的 | Import seeded hot symbols
from .symbol_seed import search_symbols as seed_search_symbols  # 导入种子搜索 | Import seeded search


def _watchlist_out(obj: MarketWatchlistModel) -> WatchlistOutSchema:
    """把自选股 ORM 行转成响应 | Convert a watchlist row into a response."""
    return WatchlistOutSchema(  # 构造响应 | Build the response
        id=obj.id,  # 主键 | ID
        market=obj.market,  # 市场 | Market
        symbol=obj.symbol,  # 标的 | Symbol
        name=obj.name,  # 名称 | Name
        created_time=obj.created_time,  # 创建时间 | Created at
    )  # 响应构造结束 | End of response


def _check_market(market: str) -> None:
    """校验市场取值，未知市场抛业务异常 | Reject unknown market values with a domain error."""
    if market not in MARKETS:  # 白名单比对 | Whitelist check
        raise CustomException(msg=f"未知市场：{market}", code=RET.BAD_REQUEST.code)  # 未知市场拒绝 | Reject unknown market


async def list_watchlist(db: AsyncSession, user_id: int) -> list[WatchlistOutSchema]:
    """查询当前用户的自选股列表 | List the current user's watchlist.

    参数 / Parameters:
        - db: 异步数据库会话 | The async database session.
        - user_id: 当前登录用户 ID | Current user id.

    返回 / Returns:
        自选股响应列表（按创建时间升序）| Watchlist responses ordered by creation time.
    """
    rows = (  # 构造按用户过滤的查询 | Build a per-user query
        await db.execute(  # 执行查询 | Execute the query
            select(MarketWatchlistModel)  # 选择自选股模型 | Select the watchlist model
            .where(  # 过滤条件 | Filter conditions
                MarketWatchlistModel.user_id == user_id,  # 只看自己的 | Only the owner's rows
                MarketWatchlistModel.is_deleted.is_(False),  # 未删除 | Not soft-deleted
            )
            .order_by(MarketWatchlistModel.created_time.asc())  # 按创建时间升序 | Oldest first
        )
    ).scalars().all()  # 取回全部行 | Fetch all rows
    return [_watchlist_out(row) for row in rows]  # 转响应 | Convert to responses


async def add_watchlist(db: AsyncSession, user_id: int, data: WatchlistCreateSchema) -> WatchlistOutSchema:
    """新增自选股（同用户同市场同代码幂等）| Add a watchlist entry (idempotent per user/market/symbol).

    参数 / Parameters:
        - db: 异步数据库会话 | The async database session.
        - user_id: 当前登录用户 ID | Current user id.
        - data: 新增参数（market/symbol/name）| Create payload.

    返回 / Returns:
        自选股响应；重复添加返回已有记录 | The watchlist response; repeated adds return the existing row.
    """
    symbol = data.symbol  # schema 已 strip 并拒绝空白 | Schema already stripped and rejected blanks
    existing = (  # 查询是否已有同代码记录 | Check for an existing row with the same symbol
        await db.execute(  # 执行查询 | Execute the query
            select(MarketWatchlistModel).where(  # 构造查询条件 | Build query conditions
                MarketWatchlistModel.user_id == user_id,  # 同用户 | Same user
                MarketWatchlistModel.market == data.market,  # 同市场 | Same market
                MarketWatchlistModel.symbol == symbol,  # 同代码 | Same symbol
                MarketWatchlistModel.is_deleted.is_(False),  # 未删除 | Not soft-deleted
            )
        )
    ).scalar_one_or_none()  # 至多一条 | At most one row
    if existing:  # 已存在则幂等返回 | Return the existing row idempotently
        return _watchlist_out(existing)  # 返回已有记录 | Return the existing record

    obj = MarketWatchlistModel(  # 构造新记录 | Build the new row
        user_id=user_id,  # 所属用户 | Owner
        market=data.market,  # 市场 | Market
        symbol=symbol,  # 标的 | Symbol
        name=(data.name or "").strip(),  # 名称去空白 | Stripped name
    )  # 记录构造结束 | End of row construction
    db.add(obj)  # 加入会话 | Add to session
    await db.commit()  # 提交 | Commit
    await db.refresh(obj)  # 回读生成字段 | Refresh generated fields
    return _watchlist_out(obj)  # 返回新记录 | Return the new record


async def remove_watchlist(db: AsyncSession, user_id: int, watchlist_id: int) -> None:
    """删除自选股（仅本人记录）| Remove a watchlist entry (owner only).

    参数 / Parameters:
        - db: 异步数据库会话 | The async database session.
        - user_id: 当前登录用户 ID | Current user id.
        - watchlist_id: 自选股主键 | Watchlist row id.

    流程 / Logic: 按用户过滤后删除（硬删除，与密钥/持仓删除一致），找不到即抛业务异常 | Delete after filtering by owner (hard delete, consistent with key/position removal); raise when not found.
    """
    obj = (  # 查询本人记录 | Fetch the owner's row
        await db.execute(  # 执行查询 | Execute the query
            select(MarketWatchlistModel).where(  # 构造查询条件 | Build query conditions
                MarketWatchlistModel.id == watchlist_id,  # 按主键 | By id
                MarketWatchlistModel.user_id == user_id,  # 只删自己的 | Owner only
                MarketWatchlistModel.is_deleted.is_(False),  # 未删除 | Not soft-deleted
            )
        )
    ).scalar_one_or_none()  # 至多一条 | At most one row
    if obj is None:  # 找不到记录 | Row not found
        raise CustomException(msg="自选股不存在或无权删除", code=RET.BAD_REQUEST.code)  # 抛业务异常 | Raise domain error
    await db.delete(obj)  # 删除记录（硬删除）| Delete the row (hard delete)
    await db.commit()  # 提交 | Commit


def hot_symbols(market: str, limit: int = 10) -> list[dict[str, str]]:
    """返回指定市场的热门标的 | Return hot symbols for a market.

    参数 / Parameters:
        - market: 市场取值 | Market key.
        - limit: 最多返回条数 | Maximum rows.

    返回 / Returns:
        ``[{"market", "symbol", "name"}, ...]`` | List of symbol dicts.
    """
    _check_market(market)  # 校验市场 | Validate the market
    return seed_hot_symbols(market, limit=limit)  # 走种子数据 | Serve from the seed


def search_symbols(market: str, keyword: str, limit: int = 20) -> list[dict[str, str]]:
    """按关键词检索标的（精确代码优先）| Search symbols by keyword (exact code first).

    参数 / Parameters:
        - market: 市场取值 | Market key.
        - keyword: 关键词，命中代码或名称 | Keyword matched against code or name.
        - limit: 最多返回条数 | Maximum rows.

    返回 / Returns:
        匹配的标的列表 | Matching symbol dicts.
    """
    _check_market(market)  # 校验市场 | Validate the market
    return seed_search_symbols(market, keyword, limit=limit)  # 走种子数据 | Serve from the seed
