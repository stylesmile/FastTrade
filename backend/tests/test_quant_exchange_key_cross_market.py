"""持仓快照密钥的跨市场兼容测试。

背景：账户管理的「Web3」与「币安」两个页面都是 binance 柜台、指向同一 Binance
主机，用户在这两处配置的模拟盘/实盘密钥应都能被「模拟盘持仓」(/quant, market=web3)
与「实盘持仓」页使用。此前 _pick_key 只按请求市场的 market 过滤，导致在「币安」页
加的 paper 密钥在 /quant/exchange-positions?env=paper 上报「尚未配置交易所密钥」。

本测试锁定：
1. 币安市场下的 paper 密钥可被 /quant（web3）自动选中
2. 请求市场自己的密钥优先于兄弟市场
3. env 隔离不被放宽（paper 请求绝不回退到 live 密钥）
4. 反向也成立（web3 密钥可被 /account/binance 持仓页使用）
"""

import uuid

from app.modules.quant_account import exchange_feed
from app.modules.quant_account import service as account_service


def _unique(prefix: str) -> str:
    """生成唯一密钥名，避免与库内既有数据冲突。"""
    return f"ut-{prefix}-{uuid.uuid4().hex[:8]}"


def _stub_fetch(monkeypatch, captured: dict) -> None:
    """把交易所拉取替换为桩，记录实际使用的主机与解密后的密钥。"""

    async def fake_fetch(base_url, api_key, api_secret, *, client=None):
        captured.update(base_url=base_url, api_key=api_key, api_secret=api_secret)
        return {"balances": [], "positions": [], "warnings": []}

    # service 模块在导入时已绑定该函数，两个位置都替换确保桩生效
    monkeypatch.setattr(exchange_feed, "fetch_binance_account", fake_fetch)
    monkeypatch.setattr(account_service, "fetch_binance_account", fake_fetch)


def _create_key(test_client, auth_headers, path: str, name: str, env: str = "paper") -> dict:
    """通过指定账户入口创建一把完整密钥。"""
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
    """清理测试密钥。"""
    test_client.delete(f"{path}/keys/{key_id}", headers=auth_headers)


def test_paper_snapshot_finds_key_created_under_binance_market(test_client, auth_headers, monkeypatch) -> None:
    """用户复现：币安页加的 paper 密钥，模拟盘持仓页（/quant）应能自动选中。"""
    name = _unique("binance-paper")
    created = _create_key(test_client, auth_headers, "/account/binance", name)
    captured: dict = {}
    _stub_fetch(monkeypatch, captured)
    try:
        # 页面默认行为：只传 env=paper，不传 key_id
        resp = test_client.get("/quant/exchange-positions?env=paper", headers=auth_headers)
        assert resp.status_code == 200, resp.text
        data = resp.json()["data"]
        assert data["key_name"] == name, f"应自动选中币安页加的 paper 密钥，实际 {data['key_name']}"
        assert captured["base_url"] == "https://demo-api.binance.com", "模拟盘必须走 demo 主机"
        assert captured["api_key"] == f"KEY_{name}", "应使用新增密钥的解密值拉取"
    finally:
        _delete_key(test_client, auth_headers, "/account/binance", created["id"])


def test_request_market_key_preferred_over_sibling(test_client, auth_headers, monkeypatch) -> None:
    """同时存在 web3 与 binance 的 paper 密钥时，优先使用请求市场（web3）自己的。"""
    web3_name = _unique("web3-paper")
    binance_name = _unique("binance-paper")
    web3_key = _create_key(test_client, auth_headers, "/account/web3", web3_name)
    binance_key = _create_key(test_client, auth_headers, "/account/binance", binance_name)
    captured: dict = {}
    _stub_fetch(monkeypatch, captured)
    try:
        resp = test_client.get("/quant/exchange-positions?env=paper", headers=auth_headers)
        assert resp.status_code == 200, resp.text
        assert resp.json()["data"]["key_name"] == web3_name, "同市场密钥应优先"
    finally:
        _delete_key(test_client, auth_headers, "/account/web3", web3_key["id"])
        _delete_key(test_client, auth_headers, "/account/binance", binance_key["id"])


def test_paper_request_never_uses_live_key_from_sibling(test_client, auth_headers, monkeypatch) -> None:
    """env 隔离：币安市场只有 live 密钥时，模拟盘快照不得回退使用它。"""
    name = _unique("binance-live")
    created = _create_key(test_client, auth_headers, "/account/binance", name, env="live")
    captured: dict = {}
    _stub_fetch(monkeypatch, captured)
    try:
        resp = test_client.get("/quant/exchange-positions?env=paper", headers=auth_headers)
        assert resp.status_code == 400, resp.text
        assert not captured, "不得用 live 密钥拉取模拟盘快照"
    finally:
        _delete_key(test_client, auth_headers, "/account/binance", created["id"])


def test_web3_key_usable_from_binance_market_page(test_client, auth_headers, monkeypatch) -> None:
    """反向：web3 页加的 paper 密钥，币安账户的持仓快照页也应能用。"""
    name = _unique("web3-paper-reverse")
    created = _create_key(test_client, auth_headers, "/account/web3", name)
    captured: dict = {}
    _stub_fetch(monkeypatch, captured)
    try:
        resp = test_client.get("/account/binance/exchange-positions?env=paper", headers=auth_headers)
        assert resp.status_code == 200, resp.text
        assert resp.json()["data"]["key_name"] == name, "web3 密钥应可被币安持仓页使用"
    finally:
        _delete_key(test_client, auth_headers, "/account/web3", created["id"])
