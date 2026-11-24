"""行情域自选股与标的检索回归测试。

覆盖：
    1. 自选股添加 / 列表 / 删除闭环，重复添加幂等返回同一条
    2. 自选股按用户隔离，他人数据不出现在列表里
    3. 非法市场与空白代码被拒绝
    4. 热门标的按市场返回且市场隔离
    5. 标的搜索命中代码或名称，精确代码优先，市场隔离
    6. 未登录拒绝访问
"""

import asyncio
import uuid

from app.core.database import async_db_session
from app.modules.market.model import MarketWatchlistModel


def _data(resp):
    """断言成功响应并取出 data 字段。"""
    assert resp.status_code == 200, resp.text
    return resp.json()["data"]


def _unique(prefix: str) -> str:
    """生成唯一测试代码，避免用例间互相污染。"""
    return f"ut-{prefix}-{uuid.uuid4().hex[:8].upper()}"


def _add(test_client, auth_headers, market: str, symbol: str, name: str = "测试标的"):
    """添加一条自选股并返回响应 data。"""
    return _data(test_client.post("/market/watchlist", json={"market": market, "symbol": symbol, "name": name}, headers=auth_headers))


def test_watchlist_add_list_remove_roundtrip(test_client, auth_headers) -> None:
    """添加后出现在列表，删除后从列表消失。"""
    symbol = _unique("SYM")
    created = _add(test_client, auth_headers, "crypto", symbol)
    assert created["market"] == "crypto"
    assert created["symbol"] == symbol

    rows = _data(test_client.get("/market/watchlist", headers=auth_headers))
    assert any(r["id"] == created["id"] for r in rows), "添加后列表应包含该条"

    resp = test_client.delete(f"/market/watchlist/{created['id']}", headers=auth_headers)
    assert resp.status_code == 200, resp.text

    rows = _data(test_client.get("/market/watchlist", headers=auth_headers))
    assert all(r["id"] != created["id"] for r in rows), "删除后列表不应再包含该条"


def test_watchlist_add_is_idempotent(test_client, auth_headers) -> None:
    """同一用户同市场同代码重复添加返回同一条，列表只保留一条。"""
    symbol = _unique("SYM")
    try:
        first = _add(test_client, auth_headers, "crypto", symbol, "首次")
        second = _add(test_client, auth_headers, "crypto", symbol, "再次")
        assert second["id"] == first["id"], "重复添加应幂等返回已有记录"

        rows = [r for r in _data(test_client.get("/market/watchlist", headers=auth_headers)) if r["symbol"] == symbol]
        assert len(rows) == 1, "同代码只应保留一条"
    finally:
        rows = [r for r in _data(test_client.get("/market/watchlist", headers=auth_headers)) if r["symbol"] == symbol]
        for row in rows:
            test_client.delete(f"/market/watchlist/{row['id']}", headers=auth_headers)


def test_watchlist_rejects_invalid_payload(test_client, auth_headers) -> None:
    """非法市场与空白代码必须被拒绝（422/400），不落库。"""
    resp = test_client.post("/market/watchlist", json={"market": "moon", "symbol": "X", "name": "x"}, headers=auth_headers)
    assert resp.status_code in (400, 422), resp.text

    resp = test_client.post("/market/watchlist", json={"market": "crypto", "symbol": "   ", "name": "x"}, headers=auth_headers)
    assert resp.status_code in (400, 422), resp.text


def test_watchlist_isolated_by_user(test_client, auth_headers) -> None:
    """他人（user_id 不同）的自选股不出现在当前用户列表里。"""
    symbol = _unique("SYM")
    created = _add(test_client, auth_headers, "crypto", symbol)

    async def insert_other() -> int:
        """插入一条属于其他用户的同代码记录，返回其主键。"""
        async with async_db_session() as db:
            other = MarketWatchlistModel(user_id=999_999, market="crypto", symbol=symbol, name="他人记录")
            db.add(other)
            await db.commit()
            await db.refresh(other)
            return other.id

    async def remove_other(other_id: int) -> None:
        """清理他人记录，避免污染数据库。"""
        async with async_db_session() as db:
            row = await db.get(MarketWatchlistModel, other_id)
            if row is not None:
                await db.delete(row)
                await db.commit()

    other_id = asyncio.run(insert_other())
    try:
        rows = [r for r in _data(test_client.get("/market/watchlist", headers=auth_headers)) if r["symbol"] == symbol]
        assert len(rows) == 1, "只应看到自己的记录"
        assert rows[0]["id"] == created["id"]
    finally:
        asyncio.run(remove_other(other_id))
        test_client.delete(f"/market/watchlist/{created['id']}", headers=auth_headers)


def test_hot_symbols_returns_market_only(test_client, auth_headers) -> None:
    """热门标的按市场过滤返回，且包含该市场的知名代码。"""
    rows = _data(test_client.get("/market/symbols/hot", params={"market": "crypto", "limit": 10}, headers=auth_headers))
    assert rows, "crypto 热门标的不应为空"
    assert all(r["market"] == "crypto" for r in rows), "只应返回所查市场的标的"
    assert any(r["symbol"] == "BTC/USDT" for r in rows), "crypto 热门标的应包含 BTC/USDT"

    forex = _data(test_client.get("/market/symbols/hot", params={"market": "forex", "limit": 10}, headers=auth_headers))
    assert any(r["symbol"] == "XAUUSD" for r in forex), "外汇热门标的应包含 XAUUSD"


def test_hot_symbols_rejects_unknown_market(test_client, auth_headers) -> None:
    """未知市场必须被拒绝。"""
    resp = test_client.get("/market/symbols/hot", params={"market": "moon"}, headers=auth_headers)
    assert resp.status_code in (400, 422), resp.text


def test_search_symbols_matches_symbol_or_name(test_client, auth_headers) -> None:
    """关键词命中代码或名称；精确代码匹配排在最前。"""
    by_symbol = _data(test_client.get("/market/symbols/search", params={"market": "crypto", "keyword": "btc"}, headers=auth_headers))
    assert any(r["symbol"] == "BTC/USDT" for r in by_symbol), "关键词 btc 应命中 BTC/USDT"

    exact = _data(test_client.get("/market/symbols/search", params={"market": "crypto", "keyword": "ETH/USDT"}, headers=auth_headers))
    assert exact and exact[0]["symbol"] == "ETH/USDT", "精确代码应排在结果首位"

    by_name = _data(test_client.get("/market/symbols/search", params={"market": "crypto", "keyword": "Bitcoin"}, headers=auth_headers))
    assert any(r["symbol"] == "BTC/USDT" for r in by_name), "关键词 Bitcoin 应命中 BTC/USDT"


def test_search_symbols_market_isolation(test_client, auth_headers) -> None:
    """A 股代码在加密货币市场搜不到。"""
    rows = _data(test_client.get("/market/symbols/search", params={"market": "crypto", "keyword": "AAPL"}, headers=auth_headers))
    assert rows == [], "市场之间不应串结果"


def test_market_endpoints_require_auth(test_client) -> None:
    """未登录不得访问自选股接口。"""
    resp = test_client.get("/market/watchlist")
    assert resp.status_code == 401, resp.text
