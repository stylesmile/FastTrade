"""内置标的种子：热门标的与关键词检索数据源 | Built-in symbol seed for hot symbols and search.

对外部行情源零依赖：六个市场各内置一组常用标的，供「添加自选股」弹窗的
热门标的与搜索使用。数据只增不删时保持向后兼容。
No external market-data dependency: each of the six markets ships a curated
symbol list backing the Add-to-Watchlist dialog's hot list and search.
"""

from .model import (  # 导入市场常量 | Import market constants
    MARKET_ASTOCK,
    MARKET_CRYPTO,
    MARKET_FOREX,
    MARKET_FUTURES,
    MARKET_HK_STOCK,
    MARKET_US_STOCK,
)

# 每个市场的内置标的：(symbol, name)，顺序即热门排序 | Built-in symbols per market; order = hot ranking
SYMBOL_SEED: dict[str, list[tuple[str, str]]] = {
    MARKET_US_STOCK: [
        ("AAPL", "Apple Inc."),
        ("MSFT", "Microsoft Corporation"),
        ("NVDA", "NVIDIA Corporation"),
        ("TSLA", "Tesla, Inc."),
        ("AMZN", "Amazon.com, Inc."),
        ("META", "Meta Platforms Inc."),
        ("GOOGL", "Alphabet Inc."),
        ("SPY", "SPDR S&P 500 ETF"),
        ("QQQ", "Invesco QQQ ETF"),
    ],
    MARKET_CRYPTO: [
        ("BTC/USDT", "Bitcoin"),
        ("ETH/USDT", "Ethereum"),
        ("SOL/USDT", "Solana"),
        ("BNB/USDT", "BNB"),
        ("XRP/USDT", "XRP"),
        ("DOGE/USDT", "Dogecoin"),
        ("ADA/USDT", "Cardano"),
        ("AVAX/USDT", "Avalanche"),
        ("LINK/USDT", "Chainlink"),
    ],
    MARKET_FOREX: [
        ("XAUUSD", "Gold/US Dollar"),
        ("XAGUSD", "Silver/US Dollar"),
        ("EURUSD", "Euro/US Dollar"),
        ("GBPUSD", "British Pound/US Dollar"),
        ("USDJPY", "US Dollar/Japanese Yen"),
        ("AUDUSD", "Australian Dollar/US Dollar"),
        ("USDCAD", "US Dollar/Canadian Dollar"),
    ],
    MARKET_FUTURES: [
        ("ES", "E-mini S&P 500"),
        ("NQ", "E-mini Nasdaq-100"),
        ("CL", "WTI Crude Oil"),
        ("GC", "Gold"),
        ("SI", "Silver"),
    ],
    MARKET_HK_STOCK: [
        ("00700", "腾讯控股"),
        ("01810", "小米集团"),
        ("09988", "阿里巴巴-SW"),
        ("03690", "美团-W"),
        ("00005", "汇丰控股"),
    ],
    MARKET_ASTOCK: [
        ("600519", "贵州茅台"),
        ("000858", "五粮液"),
        ("601318", "中国平安"),
        ("000001", "平安银行"),
        ("300750", "宁德时代"),
    ],
}


def _rows(market: str) -> list[dict[str, str]]:
    """把种子元组转成响应字典列表 | Convert seed tuples into response dicts."""
    return [{"market": market, "symbol": symbol, "name": name} for symbol, name in SYMBOL_SEED.get(market, [])]


def hot_symbols(market: str, limit: int = 10) -> list[dict[str, str]]:
    """返回指定市场的热门标的（保持种子顺序）| Return hot symbols for a market in seed order.

    参数 / Parameters:
        - market: 市场取值（us_stock/crypto/forex/futures/hk_stock/astock）| Market key.
        - limit: 最多返回条数 | Maximum number of rows.

    返回 / Returns:
        ``[{"market", "symbol", "name"}, ...]`` 列表 | List of symbol dicts.
    """
    return _rows(market)[: max(limit, 0)]


def search_symbols(market: str, keyword: str, limit: int = 20) -> list[dict[str, str]]:
    """按关键词检索标的：精确代码优先，其次代码前缀/包含、名称包含 | Search symbols: exact code first, then code prefix/contains, then name contains.

    参数 / Parameters:
        - market: 市场取值 | Market key.
        - keyword: 检索关键词，命中代码或名称（不区分大小写）| Keyword matched against code or name, case-insensitive.
        - limit: 最多返回条数 | Maximum number of rows.

    返回 / Returns:
        匹配的标的列表，精确代码匹配排在首位 | Matching symbols with exact code matches first.
    """
    kw = (keyword or "").strip().lower()
    if not kw:
        return []
    rows = _rows(market)
    exact = [row for row in rows if row["symbol"].lower() == kw]  # 精确代码命中 | Exact code matches
    rest = [  # 其余按代码前缀、代码包含、名称包含的顺序 | Others by code prefix, code contains, name contains
        row
        for row in rows
        if row not in exact
        and (row["symbol"].lower().startswith(kw) or kw in row["symbol"].lower() or kw in row["name"].lower())
    ]
    return (exact + rest)[: max(limit, 0)]
