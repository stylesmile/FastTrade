"""密钥连通性测试（弹窗"测试连接"按钮）的回归测试。

覆盖：
    1. 明文 Key/Secret 可直接测试（保存前验证）
    2. 已保存密钥按 key_id 测试（解密后使用）
    3. 同时探测 demo 与实盘两个环境并逐环境报告结果
    4. 全部环境失败时 passed=False 且文案可读
    5. 空载荷 / 非币安柜台按业务异常拒绝
"""

import uuid

import pytest

from app.core.exceptions import CustomException
from app.modules.quant_account import service


def _unique(prefix: str) -> str:
    """生成唯一的测试名称，避免测试间互相污染。"""
    return f"ut-{prefix}-{uuid.uuid4().hex[:8]}"


def _data(resp):
    """断言成功响应并取出 data 字段。"""
    assert resp.status_code == 200, resp.text
    return resp.json()["data"]


def _create_key(test_client, auth_headers, name: str):
    """创建一条 web3 币安密钥。"""
    body = {"name": name, "broker": "binance", "api_key": "KEY_PLAIN_123", "api_secret": "SECRET_PLAIN_456", "status": 1, "env": "paper"}
    return _data(test_client.post("/quant/keys", json=body, headers=auth_headers))


def _install_probe(monkeypatch, captured: dict, outcomes: dict[str, dict]):
    """替换 probe_binance_key：记录入参并按 base_url 返回预设结果。"""

    async def fake_probe(base_url, api_key, api_secret, *, client=None):
        captured["base_url"] = captured.get("base_url", [])
        captured["base_url"].append(base_url)
        captured["api_key"] = api_key
        captured["api_secret"] = api_secret
        return outcomes[base_url]

    monkeypatch.setattr(service, "probe_binance_key", fake_probe)


_OK = {"ok": True, "message": "连接成功"}
_FAIL = {"ok": False, "message": "连接失败：密钥无效或权限不足"}


def test_test_endpoint_uses_plaintext_credentials(test_client, auth_headers, monkeypatch) -> None:
    """保存前测试：入参明文必须原样用于探测，且两个环境都被探测。"""
    captured: dict = {}
    _install_probe(monkeypatch, captured, {"https://demo-api.binance.com": _OK, "https://api.binance.com": _OK})
    data = _data(test_client.post("/quant/keys/test", json={"api_key": "NEW_KEY", "api_secret": "NEW_SECRET"}, headers=auth_headers))
    assert captured["api_key"] == "NEW_KEY"
    assert captured["api_secret"] == "NEW_SECRET"
    assert set(captured["base_url"]) == {"https://demo-api.binance.com", "https://api.binance.com"}
    assert data["passed"] is True
    assert len(data["results"]) == 2


def test_test_endpoint_reports_per_env_results(test_client, auth_headers, monkeypatch) -> None:
    """实盘通、模拟盘不通时：passed=True，文案指明哪个环境可用。"""
    captured: dict = {}
    _install_probe(monkeypatch, captured, {"https://demo-api.binance.com": _FAIL, "https://api.binance.com": _OK})
    data = _data(test_client.post("/quant/keys/test", json={"api_key": "K", "api_secret": "S"}, headers=auth_headers))
    assert data["passed"] is True
    by_env = {row["env"]: row for row in data["results"]}
    assert by_env["live"]["ok"] is True
    assert by_env["paper"]["ok"] is False
    assert "api.binance.com" in data["message"] or "实盘" in data["message"]


def test_test_endpoint_can_test_saved_key(test_client, auth_headers, monkeypatch) -> None:
    """只传 key_id 时必须解密已保存密钥用于探测（编辑弹窗留空场景）。"""
    name = _unique("key")
    created = _create_key(test_client, auth_headers, name)
    captured: dict = {}
    _install_probe(monkeypatch, captured, {"https://demo-api.binance.com": _OK, "https://api.binance.com": _OK})
    try:
        data = _data(test_client.post("/quant/keys/test", json={"key_id": created["id"]}, headers=auth_headers))
        assert captured["api_key"] == "KEY_PLAIN_123", "必须使用解密后的明文"
        assert captured["api_secret"] == "SECRET_PLAIN_456"
        assert data["passed"] is True
    finally:
        test_client.delete(f"/quant/keys/{created['id']}", headers=auth_headers)


def test_test_endpoint_all_envs_failed(test_client, auth_headers, monkeypatch) -> None:
    """两个环境都失败时 passed=False，文案含失败原因。"""
    captured: dict = {}
    _install_probe(monkeypatch, captured, {"https://demo-api.binance.com": _FAIL, "https://api.binance.com": _FAIL})
    data = _data(test_client.post("/quant/keys/test", json={"api_key": "K", "api_secret": "S"}, headers=auth_headers))
    assert data["passed"] is False
    assert "失败" in data["message"]


def test_test_endpoint_rejects_empty_payload(test_client, auth_headers) -> None:
    """既没有明文也没有 key_id 时按业务异常拒绝。"""
    resp = test_client.post("/quant/keys/test", json={}, headers=auth_headers)
    assert resp.status_code == 400, resp.text
    assert "密钥" in str(resp.json())


def test_test_endpoint_rejects_non_binance_market(test_client, auth_headers) -> None:
    """非币安柜台市场不支持连通性测试。"""
    resp = test_client.post("/quant-futures/keys/test", json={"api_key": "K", "api_secret": "S"}, headers=auth_headers)
    assert resp.status_code == 400, resp.text
    assert "不支持" in str(resp.json())


def test_probe_result_shape() -> None:
    """probe_binance_key 的返回必须含 env/base_url/ok/message，且合约探测打 fapi 主机。"""
    import asyncio

    class _Resp:
        status_code = 200

        def json(self):
            return {"balances": []}

    class _Client:
        def __init__(self):
            self.urls = []

        async def get(self, url, *, params=None, headers=None):
            self.urls.append(url)
            return _Resp()

    from app.modules.quant_account import exchange_feed

    client = _Client()
    result = asyncio.run(exchange_feed.probe_binance_key("https://demo-api.binance.com", "k", "s", client=client))
    assert set(result) >= {"env", "base_url", "ok", "message"}
    assert result["base_url"] == "https://demo-api.binance.com"
    assert result["env"] == "paper"
    assert result["ok"] is True
    assert any(url.startswith("https://demo-fapi.binance.com") for url in client.urls), "合约探测必须打 demo-fapi"


def test_probe_reports_auth_failure() -> None:
    """网络可达但鉴权失败（401）时 ok=False，文案指向密钥/权限而不是网络。"""
    import asyncio

    class _Resp:
        def __init__(self, status_code, payload):
            self.status_code = status_code
            self._payload = payload

        def json(self):
            return self._payload

    class _Client:
        async def get(self, url, *, params=None, headers=None):
            if "ping" in url:  # 公开探活接口正常：证明网络可达 | Public ping works: the network is fine
                return _Resp(200, {})
            return _Resp(401, {"code": -2015, "msg": "Invalid API-key, IP, or permissions for action."})

    from app.modules.quant_account import exchange_feed

    result = asyncio.run(exchange_feed.probe_binance_key("https://api.binance.com", "k", "s", client=_Client()))
    assert result["ok"] is False
    assert result["env"] == "live"
    assert "密钥" in result["message"] or "权限" in result["message"]
    assert "网络" not in result["message"], "网络可达时不得误导用户去查网络"


def test_probe_reports_non_json_response() -> None:
    """代理/网关返回空体或 HTML 时必须是可读业务结论，不得泄露 json 解析器原始报错。"""
    import asyncio

    class _Resp:
        status_code = 200

        def json(self):
            raise ValueError("Expecting value: line 1 column 1 (char 0)")

    class _Client:
        async def get(self, url, *, params=None, headers=None):
            return _Resp()

    from app.modules.quant_account import exchange_feed

    result = asyncio.run(exchange_feed.probe_binance_key("https://demo-api.binance.com", "k", "s", client=_Client()))
    assert result["ok"] is False
    assert "Expecting value" not in result["message"], "不得把解析器内部报错直接抛给用户"
    assert "非 JSON" in result["message"] or "网络" in result["message"] or "连通" in result["message"]


def test_probe_distinguishes_network_failure() -> None:
    """公开探活都不通时，文案应指向网络/代理拦截，而不是密钥问题。"""
    import asyncio

    class _Resp:
        def __init__(self, status_code, payload=None, raw=False):
            self.status_code = status_code
            self._payload = payload
            self._raw = raw

        def json(self):
            if self._raw:
                raise ValueError("Expecting value: line 1 column 1 (char 0)")
            return self._payload

    class _Client:
        async def get(self, url, *, params=None, headers=None):
            return _Resp(200, raw=True)  # 一律空体/HTML：典型的代理拦截 | Empty/HTML body for everything: a classic proxy interception

    from app.modules.quant_account import exchange_feed

    result = asyncio.run(exchange_feed.probe_binance_key("https://demo-api.binance.com", "k", "s", client=_Client()))
    assert result["ok"] is False
    assert "网络" in result["message"] or "连通" in result["message"] or "拦截" in result["message"]


def test_fetch_account_raises_readable_error_on_non_json() -> None:
    """拉取账户快照遇到非 JSON 响应也要抛业务异常，而不是裸 JSONDecodeError。"""
    import asyncio

    from app.core.exceptions import CustomException
    from app.modules.quant_account import exchange_feed

    class _Resp:
        status_code = 200

        def json(self):
            raise ValueError("Expecting value: line 1 column 1 (char 0)")

    class _Client:
        async def get(self, url, *, params=None, headers=None):
            return _Resp()

    with pytest.raises(CustomException) as exc:
        asyncio.run(exchange_feed.fetch_binance_account("https://demo-api.binance.com", "k", "s", client=_Client()))
    assert "Expecting value" not in exc.value.msg
    assert exc.value.status_code in (400, 503)  # 业务异常映射的 HTTP 状态 | Domain error HTTP status


def test_service_rejects_missing_credentials() -> None:
    """service 层同样拒绝空凭据。"""
    import asyncio

    with pytest.raises(CustomException):
        asyncio.run(service.test_exchange_key(None, "web3", {}))
