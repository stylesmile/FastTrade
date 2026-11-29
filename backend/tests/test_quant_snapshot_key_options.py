"""持仓快照「自动选择密钥」下拉框的可用密钥列表测试。

背景：模拟盘持仓页调用 /quant/keys 列密钥，该端点只返回 market=web3。
用户在「账户管理 → 币安」添加的 paper 密钥落在 market=binance，虽然快照接口
的自动选择已能跨市场命中，但下拉框列不出这把密钥，表现为「没有密钥」。
另外，显式传兄弟市场 key_id 时 _pick_key 仍只按本市场查，会被误拒。

本测试锁定：
1. 快照专用密钥列表端点同时列出 web3 / binance 兄弟市场的可用密钥
2. 过滤 env：paper 页只列 paper 密钥
3. 显式 key_id 可选中兄弟市场密钥
4. 非 binance 柜台（如 astock）不互通
"""

import uuid

from app.modules.quant_account import exchange_feed


def _unique(prefix: str) -> str:
    """生成唯一密钥名。"""
    return f"ut-{prefix}-{uuid.uuid4().hex[:8]}"


def _create_key(test_client, auth_headers, path: str, name: str, env: str = "paper") -> dict:
    """创建一把完整密钥。"""
    resp = test_client.post(
        f"{path}/keys",
        json={
            "name": name,
            "broker": "binance",
            "env": env,
            "api_key": f"KEY_{name}",
            "api_secret": f"SECRET_{name}",
            "status": 1,
        },
        headers=auth_headers,
    )
    assert resp.status_code == 200, resp.text
    return resp.json()["data"]


def _delete_key(test_client, auth_headers, path: str, key_id: int) -> None:
    """清理密钥。"""
    test_client.delete(f"{path}/keys/{key_id}", headers=auth_headers)


def test_snapshot_keys_lists_sibling_market_keys(test_client, auth_headers) -> None:
    """快照密钥列表应列出 web3 与 binance 两个市场的 paper 密钥。"""
    name = _unique("binance-paper")
    created = _create_key(test_client, auth_headers, "/account/binance", name)
    try:
        resp = test_client.get("/quant/exchange-keys?env=paper", headers=auth_headers)
        assert resp.status_code == 200, resp.text
        keys = resp.json()["data"]
        assert any(key["id"] == created["id"] for key in keys), "兄弟市场密钥应出现在下拉框列表中"
    finally:
        _delete_key(test_client, auth_headers, "/account/binance", created["id"])


def test_snapshot_keys_filters_env(test_client, auth_headers) -> None:
    """paper 列表不应包含 live 密钥。"""
    live_name = _unique("binance-live")
    paper_name = _unique("web3-paper")
    live_key = _create_key(test_client, auth_headers, "/account/binance", live_name, env="live")
    paper_key = _create_key(test_client, auth_headers, "/account/web3", paper_name, env="paper")
    try:
        resp = test_client.get("/quant/exchange-keys?env=paper", headers=auth_headers)
        assert resp.status_code == 200, resp.text
        keys = resp.json()["data"]
        ids = {key["id"] for key in keys}
        assert paper_key["id"] in ids, "paper 密钥应在列表中"
        assert live_key["id"] not in ids, "live 密钥不应出现在 paper 列表"
    finally:
        _delete_key(test_client, auth_headers, "/account/binance", live_key["id"])
        _delete_key(test_client, auth_headers, "/account/web3", paper_key["id"])


def test_explicit_key_id_from_sibling_market_is_accepted(test_client, auth_headers, monkeypatch) -> None:
    """显式选中兄弟市场的 paper 密钥（下拉框选它）应能拉取快照。"""
    name = _unique("binance-explicit")
    created = _create_key(test_client, auth_headers, "/account/binance", name)
    captured: dict = {}

    async def fake_fetch(base_url, api_key, api_secret, *, client=None):
        captured.update(base_url=base_url, api_key=api_key)
        return {"balances": [], "positions": [], "warnings": []}

    monkeypatch.setattr(exchange_feed, "fetch_binance_account", fake_fetch)
    from app.modules.quant_account import service as account_service

    monkeypatch.setattr(account_service, "fetch_binance_account", fake_fetch)
    try:
        resp = test_client.get(
            f"/quant/exchange-positions?env=paper&key_id={created['id']}", headers=auth_headers
        )
        assert resp.status_code == 200, resp.text
        assert captured["api_key"] == f"KEY_{name}", "应使用显式选中的兄弟市场密钥"
    finally:
        _delete_key(test_client, auth_headers, "/account/binance", created["id"])


def test_astock_keys_not_listed_in_quant_snapshot(test_client, auth_headers) -> None:
    """非 binance 柜台密钥不应出现在 /quant 快照列表。"""
    resp = test_client.get("/quant/exchange-keys?env=paper", headers=auth_headers)
    assert resp.status_code == 200, resp.text
    assert all(key["market"] in {"web3", "binance"} for key in resp.json()["data"]), "只应列出 binance 柜台市场"
