"""币安 demo / 实盘持仓拉取的回归测试。

覆盖：
    1. paper 走 demo-api.binance.com、live 走 api.binance.com（不得混用）
    2. 余额与持仓字段归一化、汇总口径
    3. 密钥无效/权限不足时给出可操作的错误
    4. 合约权限被拒时降级为空持仓 + 告警，而不是整体失败
    5. 未知 env 与不存在的密钥按业务异常拒绝
"""

import uuid

import pytest

from app.core.exceptions import CustomException
from app.modules.quant_account import exchange_feed, service


def _unique(prefix: str) -> str:
    """生成唯一的测试名称，避免测试间互相污染。"""
    return f"ut-{prefix}-{uuid.uuid4().hex[:8]}"


def _data(resp):
    """断言成功响应并取出 data 字段。"""
    assert resp.status_code == 200, resp.text
    return resp.json()["data"]


def _create_key(test_client, auth_headers, name: str, **extra):
    """创建一条 web3 币安密钥。"""
    body = {"name": name, "broker": "binance", "api_key": "KEY_PLAIN_123", "api_secret": "SECRET_PLAIN_456", "status": 1, "env": "paper", **extra}
    return _data(test_client.post("/quant/keys", json=body, headers=auth_headers))


def _install_fetch(monkeypatch, captured: dict, payload: dict | None = None, errors: dict | None = None):
    """替换 fetch_binance_account，记录 base_url 并返回固定载荷。"""

    async def fake_fetch(base_url, api_key, api_secret, *, client=None):
        captured["base_url"] = base_url
        captured["api_key"] = api_key
        captured["api_secret"] = api_secret
        if errors and base_url in errors:
            raise errors[base_url]
        return payload or {"balances": [], "positions": [], "warnings": []}

    monkeypatch.setattr(exchange_feed, "fetch_binance_account", fake_fetch)
    monkeypatch.setattr(service, "fetch_binance_account", fake_fetch)


_CANNED = {
    "balances": [
        {"asset": "USDT", "free": 800.0, "locked": 200.0, "total": 1000.0},
        {"asset": "BTC", "free": 0.5, "locked": 0.0, "total": 0.5},
    ],
    "positions": [
        {
            "symbol": "BTCUSDT",
            "side": "long",
            "qty": 0.2,
            "entry_price": 60000.0,
            "mark_price": 61000.0,
            "unrealized_pnl": 200.0,
            "leverage": 5.0,
            "liquidation_price": 51000.0,
            "margin": 2400.0,
        },
    ],
    "warnings": [],
}


def test_paper_positions_use_demo_host(test_client, auth_headers, monkeypatch) -> None:
    """模拟盘持仓必须调用 demo-api.binance.com，不得打到真实盘。"""
    name = _unique("key")
    created = _create_key(test_client, auth_headers, name)
    captured: dict = {}
    _install_fetch(monkeypatch, captured, _CANNED)
    try:
        data = _data(test_client.get(f"/quant/exchange-positions?env=paper&key_id={created['id']}", headers=auth_headers))
        assert captured["base_url"] == "https://demo-api.binance.com"
        assert data["env"] == "paper"
        assert data["key_id"] == created["id"]
    finally:
        test_client.delete(f"/quant/keys/{created['id']}", headers=auth_headers)


def test_live_positions_use_api_host(test_client, auth_headers, monkeypatch) -> None:
    """实盘持仓必须调用 api.binance.com，不得打到 demo。"""
    name = _unique("key")
    # 显式指定密钥时 env 必须匹配：这里创建 live 密钥才能请求 live 环境（审计 U4）
    created = _create_key(test_client, auth_headers, name, env="live")
    captured: dict = {}
    _install_fetch(monkeypatch, captured, _CANNED)
    try:
        data = _data(test_client.get(f"/quant/exchange-positions?env=live&key_id={created['id']}", headers=auth_headers))
        assert captured["base_url"] == "https://api.binance.com"
        assert data["env"] == "live"
    finally:
        test_client.delete(f"/quant/keys/{created['id']}", headers=auth_headers)


def test_snapshot_is_normalized() -> None:
    """币安原始载荷必须归一化：零仓位剔除、方向推导、汇总口径正确。"""

    class _Resp:
        def __init__(self, status_code, payload):
            self.status_code = status_code
            self._payload = payload

        def json(self):
            return self._payload

    raw_positions = [
        {
            "symbol": "BTCUSDT",
            "positionAmt": "0.2",
            "entryPrice": "60000",
            "markPrice": "61000",
            "unRealizedProfit": "200.0",
            "leverage": "5",
            "liquidationPrice": "51000",
            "isolatedMargin": "2400.0",
        },
        {"symbol": "ETHUSDT", "positionAmt": "0", "entryPrice": "0", "markPrice": "3000", "unRealizedProfit": "0", "leverage": "1", "liquidationPrice": "0", "isolatedMargin": "0"},
        {"symbol": "SOLUSDT", "positionAmt": "-3", "entryPrice": "150", "markPrice": "148", "unRealizedProfit": "6.0", "leverage": "2", "liquidationPrice": "260", "isolatedMargin": "225"},
    ]

    class _Client:
        async def get(self, url, *, params=None, headers=None):
            if "positionRisk" in url:
                return _Resp(200, raw_positions)
            return _Resp(200, {"balances": [{"asset": "USDT", "free": "800.0", "locked": "200.0"}, {"asset": "BTC", "free": "0.5", "locked": "0.0"}, {"asset": "ETH", "free": "0", "locked": "0"}]})

    import asyncio

    data = asyncio.run(exchange_feed.fetch_binance_account("https://demo-api.binance.com", "k", "s", client=_Client()))
    assets = {row["asset"]: row for row in data["balances"]}
    assert assets["USDT"]["total"] == pytest.approx(1000.0)
    assert assets["USDT"]["free"] == pytest.approx(800.0)
    assert assets["BTC"]["total"] == pytest.approx(0.5)
    assert "ETH" not in assets, "零余额必须剔除"

    assert len(data["positions"]) == 2, "零仓位必须剔除"
    by_symbol = {row["symbol"]: row for row in data["positions"]}
    long_pos = by_symbol["BTCUSDT"]
    assert long_pos["side"] == "long"
    assert long_pos["qty"] == pytest.approx(0.2)
    assert long_pos["entry_price"] == pytest.approx(60000.0)
    assert long_pos["mark_price"] == pytest.approx(61000.0)
    assert long_pos["unrealized_pnl"] == pytest.approx(200.0)
    assert long_pos["leverage"] == pytest.approx(5.0)
    short_pos = by_symbol["SOLUSDT"]
    assert short_pos["side"] == "short", "负仓位必须推导为空头"
    assert short_pos["qty"] == pytest.approx(3.0), "数量取绝对值"
    assert data["fetched_at"]


def test_endpoint_reports_totals(test_client, auth_headers, monkeypatch) -> None:
    """端点必须返回未实现盈亏合计与所用密钥信息。"""
    name = _unique("key")
    created = _create_key(test_client, auth_headers, name)
    _install_fetch(monkeypatch, {}, _CANNED)
    try:
        data = _data(test_client.get(f"/quant/exchange-positions?env=paper&key_id={created['id']}", headers=auth_headers))
        assert data["total_unrealized_pnl"] == pytest.approx(200.0)
        assert data["key_id"] == created["id"]
        assert data["key_name"] == name
        assert data["fetched_at"]
    finally:
        test_client.delete(f"/quant/keys/{created['id']}", headers=auth_headers)


def test_invalid_credentials_raise_clear_error() -> None:
    """401 必须转成可操作的业务异常，而不是裸 HTTP 错误。"""

    class _Resp:
        status_code = 401

        def json(self):
            return {"code": -2015, "msg": "Invalid API-key, IP, or permissions for action."}

    class _Client:
        async def get(self, url, *, params=None, headers=None):
            return _Resp()

    with pytest.raises(CustomException) as exc:
        import asyncio

        asyncio.run(exchange_feed.fetch_binance_account("https://api.binance.com", "k", "s", client=_Client()))
    assert "密钥" in exc.value.msg or "权限" in exc.value.msg


def test_futures_denial_degrades_to_empty_positions() -> None:
    """合约权限被拒时保留余额、空持仓并给出告警，不得整体失败。"""

    class _Resp:
        def __init__(self, status_code, payload):
            self.status_code = status_code
            self._payload = payload

        def json(self):
            return self._payload

    class _Client:
        async def get(self, url, *, params=None, headers=None):
            if "positionRisk" in url:
                return _Resp(403, {"code": -2015, "msg": "Invalid API-key, IP, or permissions for action."})
            return _Resp(200, {"balances": [{"asset": "USDT", "free": "10", "locked": "0"}]})

    import asyncio

    data = asyncio.run(exchange_feed.fetch_binance_account("https://demo-api.binance.com", "k", "s", client=_Client()))
    assert data["balances"], "余额必须保留"
    assert data["positions"] == []
    assert any("合约" in item for item in data["warnings"])


def test_explicit_key_env_must_match_request(test_client, auth_headers, monkeypatch) -> None:
    """显式指定的密钥 env 必须与请求环境一致，禁止用实盘密钥查 demo 账户（审计 U4）。"""
    name = _unique("key")
    # 创建一把明确的 live 密钥，但请求 paper 环境并显式指定它
    created = _data(
        test_client.post(
            "/quant/keys",
            json={
                "name": name,
                "broker": "binance",
                "api_key": "KEY_PLAIN_123",
                "api_secret": "SECRET_PLAIN_456",
                "status": 1,
                "env": "live",
            },
            headers=auth_headers,
        )
    )
    captured: dict = {}
    _install_fetch(monkeypatch, captured, _CANNED)
    try:
        resp = test_client.get(f"/quant/exchange-positions?env=paper&key_id={created['id']}", headers=auth_headers)
        assert resp.status_code == 400, resp.text
        assert "env" in resp.json().get("message", "") or "环境" in str(resp.json())
        assert not captured, "env 不匹配时不得发起任何交易所请求"
    finally:
        test_client.delete(f"/quant/keys/{created['id']}", headers=auth_headers)


def test_unknown_env_is_rejected(test_client, auth_headers) -> None:
    """env 只接受 paper / live。"""
    resp = test_client.get("/quant/exchange-positions?env=demo", headers=auth_headers)
    assert resp.status_code in (400, 422), resp.text


def test_missing_key_is_rejected(test_client, auth_headers) -> None:
    """指定不存在的密钥必须报业务异常（HTTP 400 + 可读文案）。"""
    resp = test_client.get("/quant/exchange-positions?env=paper&key_id=99999999", headers=auth_headers)
    assert resp.status_code == 400, resp.text  # 业务异常统一映射 400 | Domain errors map to 400
    body = resp.json()
    assert "密钥" in str(body)


def test_key_selection_prefers_matching_env(test_client, auth_headers, monkeypatch) -> None:
    """存在多把密钥时，优先选 env 类型与请求环境匹配的那把。"""
    live_name = _unique("key")
    paper_name = _unique("key")
    live_key = _create_key(test_client, auth_headers, live_name, env="live")
    paper_key = _create_key(test_client, auth_headers, paper_name, env="paper")
    captured: dict = {}
    _install_fetch(monkeypatch, captured, _CANNED)
    try:
        data = _data(test_client.get("/quant/exchange-positions?env=paper", headers=auth_headers))
        assert data["key_id"] == paper_key["id"], "应选中 env=paper 的密钥"
    finally:
        test_client.delete(f"/quant/keys/{live_key['id']}", headers=auth_headers)
        test_client.delete(f"/quant/keys/{paper_key['id']}", headers=auth_headers)


def test_key_selection_falls_back_to_legacy_extra_config(test_client, auth_headers, monkeypatch) -> None:
    """旧数据只有 extra_config.env 时仍要能匹配（迁移只给默认值，不猜类型）。"""
    name = _unique("key")
    # env 字段是历史默认值，真正的类型信息在 extra_config 里——典型的老数据形态
    # The env column holds the historical default while the real type lives in extra_config.
    legacy_key = _create_key(test_client, auth_headers, name, env="paper", extra_config={"env": "live"})
    captured: dict = {}
    _install_fetch(monkeypatch, captured, _CANNED)
    try:
        data = _data(test_client.get("/quant/exchange-positions?env=live", headers=auth_headers))
        assert data["key_id"] == legacy_key["id"], "应退化匹配 extra_config.env=live 的老密钥"
    finally:
        test_client.delete(f"/quant/keys/{legacy_key['id']}", headers=auth_headers)


def test_service_rejects_non_binance_market() -> None:
    """非币安柜台的市场不支持交易所持仓同步。"""
    import asyncio

    from app.modules.quant_account import service as svc

    class _FakeDb:
        pass

    with pytest.raises(CustomException):
        asyncio.run(svc.fetch_exchange_positions(_FakeDb(), "futures", "paper"))


def test_resolve_base_url() -> None:
    """env 到主机的映射必须固定，防止误打真实盘。"""
    assert exchange_feed.resolve_base_url("paper") == "https://demo-api.binance.com"
    assert exchange_feed.resolve_base_url("live") == "https://api.binance.com"
    with pytest.raises(CustomException):
        exchange_feed.resolve_base_url("testnet")


def test_resolve_futures_base_url() -> None:
    """合约主机必须单独映射：demo-fapi / fapi，不得复用现货主机。"""
    assert exchange_feed.resolve_futures_base_url("paper") == "https://demo-fapi.binance.com"
    assert exchange_feed.resolve_futures_base_url("live") == "https://fapi.binance.com"


def test_spot_and_futures_use_separate_hosts() -> None:
    """现货打 api 主机、合约打 fapi 主机（demo 同理）；在现货主机上打 /fapi 永远 404。

    官方地址矩阵（币安模拟交易文档）：
        模拟盘现货 demo-api.binance.com / 模拟盘合约 demo-fapi.binance.com
        实盘现货 api.binance.com / 实盘合约 fapi.binance.com
    """

    class _Resp:
        def __init__(self, payload):
            self.status_code = 200
            self._payload = payload

        def json(self):
            return self._payload

    class _Client:
        def __init__(self):
            self.urls = []

        async def get(self, url, *, params=None, headers=None):
            self.urls.append(url)
            return _Resp([] if "positionRisk" in url else {"balances": []})

    import asyncio

    demo_client = _Client()
    asyncio.run(exchange_feed.fetch_binance_account("https://demo-api.binance.com", "k", "s", client=demo_client))
    assert any(url.startswith("https://demo-api.binance.com/api/v3/account") for url in demo_client.urls), "现货余额必须打 demo-api"
    assert any(url.startswith("https://demo-fapi.binance.com/fapi/v2/positionRisk") for url in demo_client.urls), "模拟盘合约必须打 demo-fapi"

    live_client = _Client()
    asyncio.run(exchange_feed.fetch_binance_account("https://api.binance.com", "k", "s", client=live_client))
    assert any(url.startswith("https://api.binance.com/api/v3/account") for url in live_client.urls), "现货余额必须打 api"
    assert any(url.startswith("https://fapi.binance.com/fapi/v2/positionRisk") for url in live_client.urls), "实盘合约必须打 fapi，不是 api"
