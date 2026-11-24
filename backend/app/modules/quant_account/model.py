"""多市场交易所密钥与持仓 ORM 模型。

两张表都用 ``market`` 字段区分 web3 / binance / astock / stock / futures，各市场共用同一套 CRUD。
密钥字段只存 ``CryptoUtil.encrypt()`` 之后的密文；是否有值通过响应的 ``has_*`` 标志表达。
"""

from sqlalchemy import Float, Index, Integer, String, Text, UniqueConstraint  # 导入列类型与约束 | Import column types and constraints
from sqlalchemy.orm import Mapped, mapped_column  # 导入 ORM 标注 | Import ORM annotations

from app.core.base_model import JSONType, ModelMixin, UserMixin  # 导入基类与 JSON 列类型 | Import base mixins and JSON column type

MARKET_WEB3 = "web3"  # Web3 市场（链上/钱包，示例柜台 binance）| Web3 market
MARKET_BINANCE = "binance"  # 币安市场（中心化交易所）| Binance market
MARKET_ASTOCK = "astock"  # A 股市场（中泰 XTP）| A-share market (XTP)
MARKET_STOCK = "stock"  # 股票市场（通用证券账户）| Stock market
MARKET_FUTURES = "futures"  # 期货市场（CTP）| Futures market (CTP)
MARKETS = (MARKET_WEB3, MARKET_BINANCE, MARKET_ASTOCK, MARKET_STOCK, MARKET_FUTURES)  # 允许的市场取值 | Allowed markets

# 市场与柜台类型的对应关系 | Market-to-broker mapping
EXPECTED_BROKER = {
    MARKET_WEB3: "binance",
    MARKET_BINANCE: "binance",
    MARKET_ASTOCK: "xtp",
    MARKET_STOCK: "stock",
    MARKET_FUTURES: "ctp",
}


class QuantExchangeKeyModel(ModelMixin, UserMixin):
    """交易所密钥：按市场隔离，敏感字段加密落库 | Exchange credentials, isolated by market.

    关键字段 | Key fields:
        - market: web3 / binance / astock / stock / futures
        - broker: binance / xtp / ctp
        - env: paper-模拟盘 / live-实盘，决定这把密钥用于哪个环境 | Environment the key belongs to
        - api_key / api_secret: 加密后的密文，绝不返回明文 | Encrypted ciphertext, never returned in plain
        - extra_config: 非敏感扩展配置（如 CTP 交易/行情地址）| Non-sensitive extras
    """

    __tablename__ = "quant_exchange_key"  # 表名 | Table name
    __table_args__ = (  # 表级约束 | Table-level constraints
        UniqueConstraint("market", "name", name="uq_quant_exchange_key_market_name"),  # 同市场内名称唯一 | Name unique per market
        Index("ix_quant_exchange_key_market", "market"),  # 按市场过滤的索引 | Index for market filtering
    )

    market: Mapped[str] = mapped_column(String(16), nullable=False, default=MARKET_WEB3, comment="市场：web3/binance/astock/stock/futures")  # 市场 | Market
    name: Mapped[str] = mapped_column(String(150), nullable=False, comment="密钥名称")  # 密钥名称 | Credential name
    broker: Mapped[str] = mapped_column(String(32), nullable=False, comment="柜台类型：binance/xtp/ctp")  # 柜台类型 | Broker type
    env: Mapped[str] = mapped_column(String(16), nullable=False, default="paper", server_default="paper", comment="使用环境：paper-模拟盘，live-实盘")  # 使用环境（server_default 与迁移一致，保证存量行回填）| Environment (server_default matches the migration so existing rows backfill)
    api_key: Mapped[str | None] = mapped_column(Text, nullable=True, default=None, comment="加密后的 API Key")  # 加密 API Key | Encrypted key
    api_secret: Mapped[str | None] = mapped_column(Text, nullable=True, default=None, comment="加密后的 API Secret")  # 加密 API Secret | Encrypted secret
    extra_config: Mapped[dict | None] = mapped_column(JSONType, nullable=True, default=None, comment="非敏感扩展配置 JSON")  # 扩展配置 | Extras
    status: Mapped[int] = mapped_column(Integer, nullable=False, default=1, comment="状态：0-停用，1-启用")  # 状态 | Status
    description: Mapped[str | None] = mapped_column(Text, nullable=True, default=None, comment="备注")  # 备注 | Description


class QuantPositionModel(ModelMixin, UserMixin):
    """持仓记录：手动登记或校正各市场持仓 | Position record for manual entry or correction.

    关键字段 | Key fields:
        - market: web3 / binance / astock / stock / futures
        - symbol / direction: 同市场内唯一 | Unique per market
        - qty / avg_price: 数量与均价 | Quantity and average price
    """

    __tablename__ = "quant_position"  # 表名 | Table name
    __table_args__ = (  # 表级约束 | Table-level constraints
        UniqueConstraint("market", "symbol", "direction", name="uq_quant_position_market_symbol_side"),  # 同市场同标的同方向唯一 | Unique per market/symbol/direction
        Index("ix_quant_position_market", "market"),  # 按市场过滤的索引 | Index for market filtering
    )

    market: Mapped[str] = mapped_column(String(16), nullable=False, default=MARKET_WEB3, comment="市场：web3/binance/astock/stock/futures")  # 市场 | Market
    symbol: Mapped[str] = mapped_column(String(64), nullable=False, comment="交易标的，如 BTC/USDT、600519.SH")  # 交易标的 | Symbol
    direction: Mapped[str] = mapped_column(String(16), nullable=False, default="long", comment="方向：long-多，short-空")  # 方向 | Direction
    qty: Mapped[float] = mapped_column(Float, nullable=False, default=0.0, comment="持仓数量")  # 数量 | Quantity
    avg_price: Mapped[float] = mapped_column(Float, nullable=False, default=0.0, comment="持仓均价")  # 均价 | Average price
    status: Mapped[int] = mapped_column(Integer, nullable=False, default=1, comment="状态：0-平仓，1-持有")  # 状态 | Status
    description: Mapped[str | None] = mapped_column(Text, nullable=True, default=None, comment="备注")  # 备注 | Description
