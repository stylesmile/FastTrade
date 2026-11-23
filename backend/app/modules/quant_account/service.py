"""多市场密钥与持仓的业务服务。

所有查询都按 ``market`` 过滤，保证 web3 / A股 / 期货数据互相隔离。
密钥明文只在写入时经 ``CryptoUtil.encrypt`` 变成密文，响应一律脱敏。
"""

from sqlalchemy import select  # 导入查询构造器 | Import query builder
from sqlalchemy.ext.asyncio import AsyncSession  # 导入异步会话 | Import async session

from app.core.exceptions import CustomException  # 导入业务异常 | Import domain exception
from app.utils.crypto_util import CryptoUtil  # 导入敏感字段加解密 | Import secret encryption helper

from .model import QuantExchangeKeyModel, QuantPositionModel  # 导入两张表模型 | Import both models
from .schema import (  # 导入请求/响应模型 | Import request and response schemas
    ExchangeKeyCreateSchema,
    ExchangeKeyOutSchema,
    ExchangeKeyUpdateSchema,
    PositionCreateSchema,
    PositionOutSchema,
    PositionUpdateSchema,
)


def _key_out(obj: QuantExchangeKeyModel) -> ExchangeKeyOutSchema:
    """把 ORM 行转成脱敏响应，绝不携带密钥明文 | Convert a row into a masked response."""
    return ExchangeKeyOutSchema(  # 构造响应 | Build the response
        id=obj.id,  # 主键 | ID
        market=obj.market,  # 市场 | Market
        name=obj.name,  # 名称 | Name
        broker=obj.broker,  # 柜台 | Broker
        has_api_key=bool(obj.api_key),  # 是否配置了 Key | Whether a key exists
        has_api_secret=bool(obj.api_secret),  # 是否配置了 Secret | Whether a secret exists
        extra_config=obj.extra_config,  # 扩展配置 | Extras
        status=obj.status,  # 状态 | Status
        description=obj.description,  # 备注 | Description
        created_time=obj.created_time,  # 创建时间 | Created at
    )  # 响应构造结束 | End of response


def _position_out(obj: QuantPositionModel) -> PositionOutSchema:
    """把持仓 ORM 行转成响应 | Convert a position row into a response."""
    return PositionOutSchema(  # 构造响应 | Build the response
        id=obj.id,  # 主键 | ID
        market=obj.market,  # 市场 | Market
        symbol=obj.symbol,  # 标的 | Symbol
        direction=obj.direction,  # 方向 | Direction
        qty=obj.qty,  # 数量 | Quantity
        avg_price=obj.avg_price,  # 均价 | Average price
        status=obj.status,  # 状态 | Status
        description=obj.description,  # 备注 | Description
        created_time=obj.created_time,  # 创建时间 | Created at
    )  # 响应构造结束 | End of response


async def _get_key(db: AsyncSession, market: str, key_id: int) -> QuantExchangeKeyModel:
    """按市场取密钥行，不存在则抛业务异常 | Fetch a credential in a market or raise."""
    obj = (
        await db.execute(select(QuantExchangeKeyModel).where(QuantExchangeKeyModel.id == key_id, QuantExchangeKeyModel.market == market))
    ).scalar_one_or_none()  # 查行 | Fetch the row
    if obj is None:  # 不存在或不属于该市场 | Missing or from another market
        raise CustomException(msg="交易所密钥不存在")  # 抛业务异常 | Raise a domain error
    return obj  # 返回行 | Return the row


async def _get_position(db: AsyncSession, market: str, position_id: int) -> QuantPositionModel:
    """按市场取持仓行，不存在则抛业务异常 | Fetch a position in a market or raise."""
    obj = (
        await db.execute(select(QuantPositionModel).where(QuantPositionModel.id == position_id, QuantPositionModel.market == market))
    ).scalar_one_or_none()  # 查行 | Fetch the row
    if obj is None:  # 不存在或不属于该市场 | Missing or from another market
        raise CustomException(msg="持仓记录不存在")  # 抛业务异常 | Raise a domain error
    return obj  # 返回行 | Return the row


async def list_keys(db: AsyncSession, market: str) -> list[ExchangeKeyOutSchema]:
    """查询指定市场的密钥列表（脱敏）| List masked credentials of one market."""
    rows = (await db.execute(select(QuantExchangeKeyModel).where(QuantExchangeKeyModel.market == market).order_by(QuantExchangeKeyModel.id.desc()))).scalars().all()  # 查列表 | Fetch rows
    return [_key_out(row) for row in rows]  # 逐行脱敏 | Mask every row


async def create_key(db: AsyncSession, market: str, params: ExchangeKeyCreateSchema, user_id: int | None = None) -> ExchangeKeyOutSchema:
    """新增密钥：明文加密后落库 | Create a credential, encrypting secrets at rest."""
    obj = QuantExchangeKeyModel(  # 构造 ORM 行 | Build the row
        market=market,  # 市场 | Market
        name=params.name,  # 名称 | Name
        broker=params.broker,  # 柜台 | Broker
        api_key=CryptoUtil.encrypt(params.api_key) if params.api_key else None,  # 加密 Key | Encrypt the key
        api_secret=CryptoUtil.encrypt(params.api_secret) if params.api_secret else None,  # 加密 Secret | Encrypt the secret
        extra_config=params.extra_config,  # 扩展配置 | Extras
        status=params.status,  # 状态 | Status
        description=params.description,  # 备注 | Description
        created_id=user_id,  # 创建人审计 | Audit creator
    )  # 构造结束 | End of construction
    db.add(obj)  # 加入会话 | Add to session
    await db.commit()  # 提交 | Commit
    await db.refresh(obj)  # 回读生成字段 | Refresh generated fields
    return _key_out(obj)  # 返回脱敏结果 | Return masked result


async def update_key(db: AsyncSession, market: str, key_id: int, params: ExchangeKeyUpdateSchema, user_id: int | None = None) -> ExchangeKeyOutSchema:
    """更新密钥：未传字段保留，空字符串清空 | Update a credential; omitted fields are kept."""
    obj = await _get_key(db, market, key_id)  # 取行 | Fetch the row
    updates = params.model_dump(exclude_unset=True, exclude_none=True)  # 只取显式设置且非 None 的字段 | Only explicit, non-None fields
    for field in ("api_key", "api_secret"):  # 密钥字段单独处理 | Handle secrets separately
        if field in updates:  # 本次请求包含该字段 | Included in this request
            value = updates.pop(field)  # 取出以免通用写回 | Pop before the generic loop
            setattr(obj, field, CryptoUtil.encrypt(value) if value else None)  # 非空加密、空串清空 | Encrypt or clear
    for field, value in updates.items():  # 其余字段通用写回 | Apply ordinary fields
        setattr(obj, field, value)  # 赋值 | Set the value
    obj.updated_id = user_id  # 更新人审计 | Audit updater
    await db.commit()  # 提交 | Commit
    await db.refresh(obj)  # 回读 | Refresh
    return _key_out(obj)  # 返回脱敏结果 | Return masked result


async def delete_key(db: AsyncSession, market: str, key_id: int) -> None:
    """删除指定市场的密钥 | Delete a credential of one market."""
    obj = await _get_key(db, market, key_id)  # 取行 | Fetch the row
    await db.delete(obj)  # 删除 | Delete
    await db.commit()  # 提交 | Commit


async def list_positions(db: AsyncSession, market: str) -> list[PositionOutSchema]:
    """查询指定市场持仓 | List positions of one market."""
    rows = (await db.execute(select(QuantPositionModel).where(QuantPositionModel.market == market).order_by(QuantPositionModel.id.desc()))).scalars().all()  # 查列表 | Fetch rows
    return [_position_out(row) for row in rows]  # 逐行转换 | Convert every row


async def create_position(db: AsyncSession, market: str, params: PositionCreateSchema, user_id: int | None = None) -> PositionOutSchema:
    """新增持仓 | Create a position."""
    obj = QuantPositionModel(  # 构造 ORM 行 | Build the row
        market=market,  # 市场 | Market
        symbol=params.symbol,  # 标的 | Symbol
        direction=params.direction,  # 方向 | Direction
        qty=params.qty,  # 数量 | Quantity
        avg_price=params.avg_price,  # 均价 | Average price
        status=params.status,  # 状态 | Status
        description=params.description,  # 备注 | Description
        created_id=user_id,  # 创建人审计 | Audit creator
    )  # 构造结束 | End of construction
    db.add(obj)  # 加入会话 | Add to session
    await db.commit()  # 提交 | Commit
    await db.refresh(obj)  # 回读 | Refresh
    return _position_out(obj)  # 返回结果 | Return the result


async def update_position(db: AsyncSession, market: str, position_id: int, params: PositionUpdateSchema, user_id: int | None = None) -> PositionOutSchema:
    """更新持仓 | Update a position."""
    obj = await _get_position(db, market, position_id)  # 取行 | Fetch the row
    for field, value in params.model_dump(exclude_unset=True, exclude_none=True).items():  # 只写显式字段 | Only explicit fields
        setattr(obj, field, value)  # 赋值 | Set the value
    obj.updated_id = user_id  # 更新人审计 | Audit updater
    await db.commit()  # 提交 | Commit
    await db.refresh(obj)  # 回读 | Refresh
    return _position_out(obj)  # 返回结果 | Return the result


async def delete_position(db: AsyncSession, market: str, position_id: int) -> None:
    """删除指定市场的持仓 | Delete a position of one market."""
    obj = await _get_position(db, market, position_id)  # 取行 | Fetch the row
    await db.delete(obj)  # 删除 | Delete
    await db.commit()  # 提交 | Commit
