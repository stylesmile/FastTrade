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
    env: str = Field(pattern="^(paper|live)$", description="使用环境：paper-模拟盘，live-实盘；必填，避免实盘密钥被误标")  # 使用环境 | Environment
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
    env: str | None = Field(default=None, pattern="^(paper|live)$", description="新使用环境：paper-模拟盘，live-实盘")  # 使用环境 | Environment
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
    env: str = Field(description="使用环境：paper-模拟盘，live-实盘")  # 使用环境 | Environment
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


class ExchangeBalanceOutSchema(BaseModel):
    """交易所资产余额（归一化）| Normalized exchange balance."""

    asset: str = Field(description="资产符号，如 USDT")  # 资产 | Asset
    free: float = Field(description="可用数量")  # 可用 | Free
    locked: float = Field(description="冻结数量")  # 冻结 | Locked
    total: float = Field(description="合计 = 可用 + 冻结")  # 合计 | Total


class ExchangePositionOutSchema(BaseModel):
    """交易所合约持仓（归一化）| Normalized exchange position."""

    symbol: str = Field(description="合约交易对，如 BTCUSDT")  # 交易对 | Symbol
    side: str = Field(description="方向：long/short")  # 方向 | Side
    qty: float = Field(description="持仓数量（绝对值）")  # 数量 | Quantity
    entry_price: float = Field(description="开仓均价")  # 开仓价 | Entry price
    mark_price: float = Field(description="标记价格")  # 标记价 | Mark price
    unrealized_pnl: float = Field(description="未实现盈亏（计价币）")  # 未实现盈亏 | Unrealized PnL
    leverage: float = Field(description="杠杆倍数")  # 杠杆 | Leverage
    liquidation_price: float = Field(description="强平价格，0 表示不适用")  # 强平价 | Liquidation price
    margin: float = Field(description="占用保证金")  # 保证金 | Margin


class ExchangeAccountSnapshotOutSchema(BaseModel):
    """交易所账户快照：余额 + 合约持仓 + 汇总 | Exchange account snapshot."""

    env: str = Field(description="环境：paper-模拟盘（demo-api/demo-fapi.binance.com），live-实盘（api/fapi.binance.com）")  # 环境 | Env
    base_url: str = Field(description="实际请求的币安主机")  # 主机 | Host
    key_id: int = Field(description="本次使用的密钥 ID")  # 密钥 | Credential id
    key_name: str = Field(description="本次使用的密钥名称")  # 名称 | Credential name
    balances: list[ExchangeBalanceOutSchema] = Field(default_factory=list, description="资产余额列表，已剔除零余额")  # 余额 | Balances
    positions: list[ExchangePositionOutSchema] = Field(default_factory=list, description="合约持仓列表，已剔除零仓位")  # 持仓 | Positions
    total_unrealized_pnl: float = Field(default=0.0, description="未实现盈亏合计")  # 汇总 | Total PnL
    warnings: list[str] = Field(default_factory=list, description="降级告警，如合约权限被拒")  # 告警 | Warnings
    fetched_at: str = Field(description="拉取时刻（UTC ISO8601）")  # 拉取时刻 | Fetch time


class ExchangePositionCloseSchema(BaseModel):
    """逐仓平仓请求 | Per-position close request."""

    env: str = Field(pattern="^(paper|live)$", description="环境：paper-模拟盘，live-实盘")  # 环境 | Environment
    symbol: str = Field(min_length=1, max_length=40, description="合约交易对，如 BTCUSDT")  # 合约 | Futures symbol
    side: str = Field(pattern="^(long|short)$", description="持仓方向：long-平多，short-平空")  # 方向 | Position side
    key_id: int | None = Field(default=None, description="指定密钥 ID；不传时按 env 自动挑选")  # 密钥 | Credential id


class ExchangePositionCloseOutSchema(BaseModel):
    """逐仓平仓结果 | Per-position close result."""

    symbol: str = Field(description="合约交易对")  # 合约 | Symbol
    side: str = Field(description="原持仓方向")  # 方向 | Side
    closed: int = Field(description="平仓笔数，0 表示当前无持仓")  # 笔数 | Closed count
    fills: list[dict] = Field(default_factory=list, description="成交明细")  # 成交 | Fills
    message: str | None = Field(default=None, description="说明（如当前无持仓）")  # 说明 | Message
    key_id: int | None = Field(default=None, description="本次使用的密钥 ID")  # 密钥 | Key id
    key_name: str | None = Field(default=None, description="本次使用的密钥名称")  # 名称 | Key name
    env: str | None = Field(default=None, description="环境")  # 环境 | Env


class KeyTestSchema(BaseModel):
    """密钥连通性测试参数 | Credential connectivity test parameters."""

    key_id: int | None = Field(default=None, description="已保存密钥 ID；表单留空时用它测存量密钥")  # 密钥 | Credential id
    api_key: str | None = Field(default=None, description="待测 API Key 明文（保存前验证用）")  # Key | API key
    api_secret: str | None = Field(default=None, description="待测 API Secret 明文（保存前验证用）")  # Secret | API secret


class KeyEnvProbeOutSchema(BaseModel):
    """单个环境的探测结果 | Probe result of one environment."""

    env: str = Field(description="环境：paper / live")  # 环境 | Env
    base_url: str = Field(description="探测的币安主机")  # 主机 | Host
    ok: bool = Field(description="该环境是否连通")  # 是否成功 | Success flag
    message: str = Field(description="结果说明（含合约权限提示）")  # 说明 | Message


class KeyTestOutSchema(BaseModel):
    """密钥连通性测试结论 | Credential connectivity test outcome."""

    passed: bool = Field(description="是否通过：任一环境连通即为通过")  # 结论 | Pass flag
    message: str = Field(description="结论文案，逐环境摘要")  # 文案 | Message
    results: list[KeyEnvProbeOutSchema] = Field(default_factory=list, description="逐环境探测明细")  # 明细 | Details
