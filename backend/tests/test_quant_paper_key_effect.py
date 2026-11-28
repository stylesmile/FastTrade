"""端到端验证：新增 web3 模拟盘密钥后，模拟盘持仓页应自动生效。

场景（用户实际操作）：
1. 在 web3 量化/账户管理新增一把 env=paper 的币安密钥
2. 打开「模拟盘持仓」页，页面调用 GET /quant/exchange-positions?env=paper
   （不传 key_id —— 默认自动挑选）
3. 后端应按 env=paper 选中这把密钥，并拿它去 demo-api.binance.com 拉取

本测试锁定这条链路，确保"加了 key 之后模拟盘持仓生效"。
"""

import uuid

from app.modules.quant_account import service as account_service
from app.modules.quant_account import exchange_feed


def _unique(prefix: str) -> str:
    return f"ut-{prefix}-{uuid.uuid4().hex[:8]}"


def test_added_paper_key_is_auto_picked(test_client, auth_headers, monkeypatch) -> None:
    """新增 web3 paper 密钥后，不指定 key_id 也能自动选中并用于拉取。"""
    name = _unique("paper-key")
    created = test_client.post(
        "/quant/keys",
        json={
            "name": name,
            "broker": "binance",
            "api_key": "PAPER_KEY_123",
            "api_secret": "PAPER_SECRET_456",
            "status": 1,
            "env": "paper",
        },
        headers=auth_headers,
    ).json()["data"]

    captured: dict = {}

    async def fake_fetch(base_url, api_key, api_secret, *, client=None):
        captured["base_url"] = base_url
        captured["api_key"] = api_key
        captured["api_secret"] = api_secret
        return {"balances": [{"asset": "USDT", "free": 100.0, "locked": 0.0, "total": 100.0}], "positions": [], "warnings": []}

    monkeypatch.setattr(exchange_feed, "fetch_binance_account", fake_fetch)
    monkeypatch.setattr(account_service, "fetch_binance_account", fake_fetch)

    try:
        # 页面默认行为：只传 env=paper，不传 key_id
        resp = test_client.get("/quant/exchange-positions?env=paper", headers=auth_headers)
        assert resp.status_code == 200, resp.text
        data = resp.json()["data"]
        # 生效证据：自动选中的 key 与新增的 key 一致，且走 demo 主机
        assert data["key_id"] == created["id"], "应自动选中刚新增的 paper 密钥"
        assert data["key_name"] == name
        assert captured["base_url"] == "https://demo-api.binance.com", "模拟盘必须走 demo 主机"
        assert captured["api_key"] == "PAPER_KEY_123", "应用新增密钥的解密值拉取"
    finally:
        test_client.delete(f"/quant/keys/{created['id']}", headers=auth_headers)
