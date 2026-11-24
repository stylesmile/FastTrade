"""行情域：自选股管理与标的检索 | Market domain: watchlist management and symbol lookup.

本模块为「行情 > AI 分析」页面提供后端支撑：
    1. 自选股（market_watchlist）按用户隔离的增删查；
    2. 内置热门标的与关键词检索（美股 / 加密货币 / 外汇 / 期货 / 港股 / A股）。
This module backs the Market > AI Analysis page: per-user watchlist CRUD and
built-in hot-symbol / keyword search across six markets.
"""
