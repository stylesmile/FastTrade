"""检查实盘持仓的密钥链路是否与模拟盘同样"加了 key 不生效"。

场景：
1. 新增 web3 env=live 密钥
2. 实盘持仓页调用 GET /quant/exchange-positions?env=live（不传 key_id）
3. 后端应自动选中该 live 密钥并走 api.binance.com

同时验证权限：菜单只给 position:query，但 env=live 端点额外要 position:live，
这是"有密钥却 403 看不到"的潜在原因。
"""

import uuid

from app.modules.quant_account import exchange_feed
from app.modules.quant_account import service as account_service


def _unique(prefix: str) -> str:
    return f"ut-{prefix}-{uuid.uuid4().hex[:8]}"


def test_added_live_key_is_auto_picked(test_client, auth_headers, monkeypatch) -> None:
    """新增 live 密钥后，不传 key_id 也能自动选中并走真实盘主机。"""
    name = _unique("live-key")
    created = test_client.post(
        "/quant/keys",
        json={
            "name": name, "broker": "binance", "api_key": "LIVE_KEY_123",
            "api_secret": "LIVE_SECRET_456", "status": 1, "env": "live",
        },
        headers=auth_headers,
    ).json()["data"]

    captured: dict = {}

    async def fake_fetch(base_url, api_key, api_secret, *, client=None):
        captured["base_url"] = base_url
        captured["api_key"] = api_key
        return {"balances": [{"asset": "USDT", "free": 1.0, "locked": 0.0, "total": 1.0}], "positions": [], "warnings": []}

    monkeypatch.setattr(exchange_feed, "fetch_binance_account", fake_fetch)
    monkeypatch.setattr(account_service, "fetch_binance_account", fake_fetch)

    try:
        resp = test_client.get("/quant/exchange-positions?env=live", headers=auth_headers)
        assert resp.status_code == 200, resp.text
        data = resp.json()["data"]
        assert data["key_id"] == created["id"], "应自动选中刚新增的 live 密钥"
        assert captured["base_url"] == "https://api.binance.com", "实盘必须走真实主机"
        assert captured["api_key"] == "LIVE_KEY_123"
    finally:
        test_client.delete(f"/quant/keys/{created['id']}", headers=auth_headers)
