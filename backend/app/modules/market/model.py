"""行情域 ORM 模型：自选股表 | Market domain ORM models: the watchlist table.

自选股按 ``user_id`` 隔离，同一用户同市场同代码只保留一条（重复添加幂等）。
The watchlist is isolated per ``user_id``; one row per user/market/symbol, so
repeated adds are idempotent.
"""

from sqlalchemy import Index, Integer, String, UniqueConstraint  # 导入列类型与约束 | Import column types and constraints
from sqlalchemy.orm import Mapped, mapped_column  # 导入 ORM 标注 | Import ORM annotations

from app.core.base_model import ModelMixin, UserMixin  # 导入基类混入 | Import base mixins

# 支持的市场取值：美股 / 加密货币 / 外汇 / 期货 / 港股 / A股 | Supported markets
MARKET_US_STOCK = "us_stock"  # 美股 | US stocks
MARKET_CRYPTO = "crypto"  # 加密货币 | Crypto
MARKET_FOREX = "forex"  # 外汇 | Forex
MARKET_FUTURES = "futures"  # 期货 | Futures
MARKET_HK_STOCK = "hk_stock"  # 港股 | HK stocks
MARKET_ASTOCK = "astock"  # A股 | A-shares

MARKETS = (MARKET_US_STOCK, MARKET_CRYPTO, MARKET_FOREX, MARKET_FUTURES, MARKET_HK_STOCK, MARKET_ASTOCK)  # 市场白名单 | Market whitelist

# 市场中文显示名，供报错与文档使用 | Chinese display names for errors and docs
MARKET_LABELS = {
    MARKET_US_STOCK: "美股",
    MARKET_CRYPTO: "加密货币",
    MARKET_FOREX: "外汇",
    MARKET_FUTURES: "期货",
    MARKET_HK_STOCK: "港股",
    MARKET_ASTOCK: "A股",
}


class MarketWatchlistModel(ModelMixin, UserMixin):
    """自选股：用户关注的交易标的 | A user's watched trading symbols.

    关键字段 | Key fields:
        - user_id: 所属用户，自选股之间按用户隔离 | Owning user; rows are isolated per user
        - market: us_stock / crypto / forex / futures / hk_stock / astock
        - symbol: 标的代码，如 BTC/USDT、AAPL、EURUSD | Symbol code
        - name: 标的显示名，如 Bitcoin | Display name
    """

    __tablename__ = "market_watchlist"  # 表名 | Table name
    __table_args__ = (  # 表级约束 | Table-level constraints
        UniqueConstraint("user_id", "market", "symbol", name="uq_market_watchlist_user_market_symbol"),  # 同用户同市场同代码唯一 | Unique per user/market/symbol
        Index("ix_market_watchlist_user", "user_id"),  # 按用户查询的索引 | Index for per-user queries
    )

    user_id: Mapped[int] = mapped_column(Integer, nullable=False, comment="所属用户ID")  # 所属用户 | Owning user
    market: Mapped[str] = mapped_column(String(16), nullable=False, default=MARKET_CRYPTO, comment="市场：us_stock/crypto/forex/futures/hk_stock/astock")  # 市场 | Market
    symbol: Mapped[str] = mapped_column(String(64), nullable=False, comment="标的代码，如 BTC/USDT、AAPL、EURUSD")  # 标的代码 | Symbol code
    name: Mapped[str] = mapped_column(String(150), nullable=False, default="", comment="标的显示名，如 Bitcoin")  # 显示名 | Display name
