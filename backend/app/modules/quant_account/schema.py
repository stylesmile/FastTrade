"""多市场密钥与持仓的请求/响应模型。

密钥字段在响应里**不出现明文**，只有 ``has_api_key`` / ``has_api_secret`` 布尔标志；
更新时空字符串表示清空、字段不传（或 None）表示保留原值。
"""

from datetime import datetime  # 导入时间类型 | Import datetime type

from pydantic import BaseModel, Field  # 导入 Pydantic 基类与字段声明 | Import Pydantic base and field helper


class ExchangeKeyCreateSchema(BaseModel):
    """新增交易所密钥参数 | Create exchange credential."""

    name: str = Field(min_length=1, max_length=150, description="密钥名称，同市场内唯一")  # 名称 | Name
    broker: str = Field(min_length=1, max_length=32, description="柜台类型：binance / xtp / ctp")  # 柜台类型 | Broker type
    api_key: str | None = Field(default=None, description="API Key 明文；写入后加密存储，不在响应中回显")  # API Key | API key
    api_secret: str | None = Field(default=None, description="API Secret 明文；写入后加密存储，不在响应中回显")  # API Secret | API secret
    extra_config: dict | None = Field(default=None, description="非敏感扩展配置，如 CTP 交易/行情地址")  # 扩展配置 | Extras
    status: int = Field(default=1, ge=0, le=1, description="状态：0-停用，1-启用")  # 状态 | Status
    description: str | None = Field(default=None, description="备注")  # 备注 | Description


class ExchangeKeyUpdateSchema(BaseModel):
    """更新交易所密钥参数 | Update exchange credential.

    密钥字段：不传或 null 表示保留原值，空字符串表示清空。
    Omitted/null keeps the stored secret; an empty string clears it.
    """

    name: str | None = Field(default=None, min_length=1, max_length=150, description="新名称")  # 名称 | Name
    broker: str | None = Field(default=None, min_length=1, max_length=32, description="新柜台类型")  # 柜台 | Broker
    api_key: str | None = Field(default=None, description="新 API Key；空串清空，null 保留")  # API Key | API key
    api_secret: str | None = Field(default=None, description="新 API Secret；空串清空，null 保留")  # API Secret | API secret
    extra_config: dict | None = Field(default=None, description="扩展配置；空对象表示清空")  # 扩展配置 | Extras
    status: int | None = Field(default=None, ge=0, le=1, description="状态：0-停用，1-启用")  # 状态 | Status
    description: str | None = Field(default=None, description="备注")  # 备注 | Description


class ExchangeKeyOutSchema(BaseModel):
    """密钥响应（脱敏）| Masked credential response."""

    id: int = Field(description="主键 ID")  # 主键 | ID
    market: str = Field(description="所属市场：web3/binance/astock/stock/futures")  # 市场 | Market
    name: str = Field(description="密钥名称")  # 名称 | Name
    broker: str = Field(description="柜台类型")  # 柜台 | Broker
    has_api_key: bool = Field(description="是否已配置 API Key（不返回内容）| Whether a key is stored")  # 是否有 Key | Has key
    has_api_secret: bool = Field(description="是否已配置 API Secret（不返回内容）| Whether a secret is stored")  # 是否有 Secret | Has secret
    extra_config: dict | None = Field(default=None, description="非敏感扩展配置")  # 扩展配置 | Extras
    status: int = Field(description="状态：0-停用，1-启用")  # 状态 | Status
    description: str | None = Field(default=None, description="备注")  # 备注 | Description
    created_time: datetime | None = Field(default=None, description="创建时间")  # 创建时间 | Created at


class PositionCreateSchema(BaseModel):
    """新增持仓参数 | Create a position."""

    symbol: str = Field(min_length=1, max_length=64, description="交易标的，如 BTC/USDT")  # 标的 | Symbol
    direction: str = Field(default="long", pattern="^(long|short)$", description="方向：long-多，short-空")  # 方向 | Direction
    qty: float = Field(gt=0, description="持仓数量，必须大于 0")  # 数量 | Quantity
    avg_price: float = Field(default=0.0, ge=0, description="持仓均价，不能为负")  # 均价 | Average price
    status: int = Field(default=1, ge=0, le=1, description="状态：0-已平，1-持有")  # 状态 | Status
    description: str | None = Field(default=None, description="备注")  # 备注 | Description


class PositionUpdateSchema(BaseModel):
    """更新持仓参数 | Update a position."""

    symbol: str | None = Field(default=None, min_length=1, max_length=64, description="新标的")  # 标的 | Symbol
    direction: str | None = Field(default=None, pattern="^(long|short)$", description="新方向")  # 方向 | Direction
    qty: float | None = Field(default=None, gt=0, description="新数量，必须大于 0")  # 数量 | Quantity
    avg_price: float | None = Field(default=None, ge=0, description="新均价")  # 均价 | Average price
    status: int | None = Field(default=None, ge=0, le=1, description="新状态")  # 状态 | Status
    description: str | None = Field(default=None, description="新备注")  # 备注 | Description


class PositionOutSchema(BaseModel):
    """持仓响应 | Position response."""

    id: int = Field(description="主键 ID")  # 主键 | ID
    market: str = Field(description="所属市场")  # 市场 | Market
    symbol: str = Field(description="交易标的")  # 标的 | Symbol
    direction: str = Field(description="方向：long/short")  # 方向 | Direction
    qty: float = Field(description="持仓数量")  # 数量 | Quantity
    avg_price: float = Field(description="持仓均价")  # 均价 | Average price
    status: int = Field(description="状态：0-已平，1-持有")  # 状态 | Status
    description: str | None = Field(default=None, description="备注")  # 备注 | Description
    created_time: datetime | None = Field(default=None, description="创建时间")  # 创建时间 | Created at
