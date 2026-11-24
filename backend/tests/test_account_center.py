"""账户管理五市场接口回归测试。

覆盖：
    1. 五个市场常量（web3 / binance / astock / stock / futures）齐备
    2. /account 域下五个市场的密钥与持仓路由可达
    3. 五市场数据按 market 字段互相隔离
    4. broker 与市场错配返回 422
    5. 密钥写入加密、响应脱敏（不回显明文）
"""

import uuid

from app.modules.quant_account.model import MARKETS

# 账户管理展示的五类账户：与 market 字段取值一一对应
ACCOUNT_MARKETS = ("web3", "binance", "astock", "stock", "futures")
# 各市场允许的柜台类型（与前端配置页保持一致）
BROKERS = {"web3": "binance", "binance": "binance", "astock": "xtp", "stock": "stock", "futures": "ctp"}


def _unique(prefix: str) -> str:
    """生成唯一测试名称，避免测试间互相污染。"""
    return f"ut-{prefix}-{uuid.uuid4().hex[:8]}"


def _data(resp):
    """断言成功响应并取出 data 字段。"""
    assert resp.status_code == 200, resp.text
    return resp.json()["data"]


def test_five_account_markets_registered() -> None:
    """五类账户的市场取值必须全部在允许列表内。"""
    for market in ACCOUNT_MARKETS:
        assert market in MARKETS, f"市场 {market} 未注册到 MARKETS"


def test_account_routes_reachable(test_client, auth_headers) -> None:
    """五个市场的密钥与持仓路由都应注册且返回 200。"""
    for market in ACCOUNT_MARKETS:
        keys = _data(test_client.get(f"/account/{market}/keys", headers=auth_headers))
        positions = _data(test_client.get(f"/account/{market}/positions", headers=auth_headers))
        assert isinstance(keys, list)
        assert isinstance(positions, list)


def test_new_markets_create_key_and_isolation(test_client, auth_headers) -> None:
    """binance / stock 市场可创建密钥，且不出现在其他市场。"""
    created_ids: list[tuple[str, int]] = []
    try:
        for market in ("binance", "stock"):
            name = _unique(f"{market}-key")
            created = _data(
                test_client.post(
                    f"/account/{market}/keys",
                    json={"name": name, "broker": BROKERS[market], "api_key": "PLAIN", "api_secret": "SECRET", "status": 1, "env": "paper"},
                    headers=auth_headers,
                )
            )
            created_ids.append((market, created["id"]))
            assert created["market"] == market
            assert created["has_api_key"] is True
            assert created["has_api_secret"] is True
            assert not created.get("api_key"), "响应不应回显 API Key 明文"
            assert not created.get("api_secret"), "响应不应回显 API Secret 明文"

            for other in ACCOUNT_MARKETS:
                if other == market:
                    continue
                ids = [row["id"] for row in _data(test_client.get(f"/account/{other}/keys", headers=auth_headers))]
                assert created["id"] not in ids, f"密钥不应出现在 {other} 市场"
    finally:
        for market, key_id in created_ids:
            test_client.delete(f"/account/{market}/keys/{key_id}", headers=auth_headers)


def test_account_key_broker_mismatch_rejected(test_client, auth_headers) -> None:
    """broker 与市场不匹配时返回 422。"""
    resp = test_client.post(
        "/account/binance/keys",
        json={"name": _unique("bad"), "broker": "ctp", "api_key": "x"},
        headers=auth_headers,
    )
    assert resp.status_code == 422, resp.text


def test_account_positions_isolated(test_client, auth_headers) -> None:
    """五市场持仓按 market 隔离；新市场也可写持仓。"""
    symbol = _unique("SYM")
    created = _data(
        test_client.post(
            "/account/stock/positions",
            json={"symbol": symbol, "direction": "long", "qty": 1.5, "avg_price": 10.0},
            headers=auth_headers,
        )
    )
    try:
        assert created["market"] == "stock"
        for market in ACCOUNT_MARKETS:
            ids = [row["id"] for row in _data(test_client.get(f"/account/{market}/positions", headers=auth_headers))]
            assert (created["id"] in ids) is (market == "stock"), f"持仓隔离失败：{market}"
    finally:
        test_client.delete(f"/account/stock/positions/{created['id']}", headers=auth_headers)
