"""行情域请求/响应模型 | Market domain request/response schemas.

自选股响应仅暴露业务字段；添加请求的市场与代码都做白名单/非空校验。
Watchlist responses expose only business fields; create requests validate the
market whitelist and non-empty symbol.
"""

from datetime import datetime  # 导入时间类型 | Import datetime type

from pydantic import BaseModel, Field, field_validator  # 导入 Pydantic 基类、字段声明与校验器 | Import Pydantic base, field helper and validator

from .model import MARKETS  # 导入市场白名单 | Import the market whitelist

_MARKET_PATTERN = "^(" + "|".join(MARKETS) + ")$"  # 市场取值正则 | Market value pattern


class WatchlistCreateSchema(BaseModel):
    """新增自选股参数 | Add a watchlist entry."""

    market: str = Field(pattern=_MARKET_PATTERN, description="市场：us_stock-美股，crypto-加密货币，forex-外汇，futures-期货，hk_stock-港股，astock-A股")  # 市场 | Market
    symbol: str = Field(min_length=1, max_length=64, description="标的代码，如 BTC/USDT、AAPL、EURUSD；不得为纯空白")  # 标的代码 | Symbol
    name: str = Field(default="", max_length=150, description="标的显示名，如 Bitcoin；可留空")  # 显示名 | Display name

    @field_validator("symbol")
    @classmethod
    def _strip_symbol(cls, value: str) -> str:
        """去除首尾空白并拒绝空白代码（422）| Strip whitespace and reject blank symbols with 422.

        参数 / Parameters:
            - value: 原始代码 | Raw symbol.

        返回 / Returns:
            去除首尾空白后的代码 | The stripped symbol.

        流程 / Logic: 先 strip，空字符串抛校验错误，避免纯空白入库 | Strip first, raise on empty so whitespace-only values never persist.
        """
        text = (value or "").strip()  # 去除首尾空白 | Strip surrounding whitespace
        if not text:  # 空白代码视为非法 | Blank symbols are invalid
            raise ValueError("标的代码不能为空")  # 抛校验错误 | Raise a validation error
        return text  # 返回规范化后的代码 | Return the normalized symbol


class WatchlistOutSchema(BaseModel):
    """自选股响应 | Watchlist entry response."""

    id: int = Field(description="主键 ID")  # 主键 | ID
    market: str = Field(description="市场：us_stock/crypto/forex/futures/hk_stock/astock")  # 市场 | Market
    symbol: str = Field(description="标的代码")  # 标的代码 | Symbol
    name: str = Field(description="标的显示名")  # 显示名 | Name
    created_time: datetime | None = Field(default=None, description="创建时间")  # 创建时间 | Created at


class SymbolOutSchema(BaseModel):
    """标的检索响应（热门/搜索共用）| Symbol lookup response (hot and search)."""

    market: str = Field(description="市场：us_stock/crypto/forex/futures/hk_stock/astock")  # 市场 | Market
    symbol: str = Field(description="标的代码")  # 标的代码 | Symbol
    name: str = Field(description="标的显示名")  # 显示名 | Name


class NewsItemSchema(BaseModel):
    """Web3 新闻条目 | Web3 news item."""

    title: str = Field(description="新闻标题")  # 标题 | Title
    link: str = Field(description="原文链接")  # 链接 | Link
    summary: str = Field(description="摘要（最多 300 字）")  # 摘要 | Summary
    pub_date: str = Field(description="发布时间，ISO 8601；原站无日期时为空串")  # 发布时间 | Published at
    source: str = Field(description="RSS 来源名称")  # 来源 | Source
