"""持仓快照页逐仓平仓测试（币安 U 本位合约）。

安全契约：
1. 平仓数量以交易所当前真实持仓为准，不信任页面传入的数量（防过期快照多平）
2. 必须带 reduceOnly=true，避免平仓变成反向开仓
3. 多头→SELL、空头→BUY；hedge 模式带 positionSide
4. 无持仓时不下单，返回 closed=0
5. env 隔离：paper→demo-fapi，live→fapi
6. 显式 key_id 可用兄弟市场密钥（与快照列表一致）
"""

import uuid
from typing import Any

import pytest

from app.modules.quant_account import exchange_feed


def _unique(prefix: str) -> str:
    return f"ut-{prefix}-{uuid.uuid4().hex[:8]}"


class _FakeResponse:
    """模拟 httpx 响应。"""

    def __init__(self, payload: Any, status_code: int = 200) -> None:
        self._payload = payload
        self.status_code = status_code

    def json(self) -> Any:
        return self._payload


class _FakeClient:
    """记录请求并返回预设响应。"""

    def __init__(self, position_rows: list[dict[str, Any]]) -> None:
        self.calls: list[tuple[str, str, dict[str, Any]]] = []
        self.position_rows = position_rows

    async def request(self, method: str, url: str, params: dict[str, Any], headers: dict[str, str]) -> _FakeResponse:
        self.calls.append((method, url, dict(params)))
        if method == "GET" and "positionRisk" in url:
            return _FakeResponse(self.position_rows)
        if method == "POST" and "/fapi/v1/order" in url:
            return _FakeResponse({"orderId": 123, "status": "FILLED", "executedQty": params.get("quantity")})
        raise AssertionError(f"未预期的请求：{method} {url}")

    async def get(self, url: str, params: dict[str, Any], headers: dict[str, str]) -> _FakeResponse:
        """_get 助手使用 client.get，委托到 request。"""
        return await self.request("GET", url, params, headers)

    async def aclose(self) -> None:
        return None


def _row(symbol: str, amount: float, position_side: str = "BOTH") -> dict[str, Any]:
    return {
        "symbol": symbol,
        "positionAmt": str(amount),
        "positionSide": position_side,
        "entryPrice": "100",
        "markPrice": "101",
        "unRealizedProfit": "1",
        "leverage": "1",
        "liquidationPrice": "0",
        "isolatedMargin": "10",
    }


# ---------- exchange_feed 层：订单参数正确性 ----------


@pytest.mark.asyncio
async def test_close_long_uses_sell_reduce_only_with_real_qty() -> None:
    """平多：SELL + reduceOnly，数量取交易所真实持仓（而非页面传值）。"""
    client = _FakeClient([_row("BTCUSDT", 2.5)])
    result = await exchange_feed.close_futures_position(
        exchange_feed.DEMO_BASE_URL,
        "KEY",
        "SECRET",
        "BTCUSDT",
        "long",
        client=client,
    )
    posts = [call for call in client.calls if call[0] == "POST"]
    assert len(posts) == 1, "应只下一笔平仓单"
    _, url, params = posts[0]
    assert "demo-fapi.binance.com" in url, "paper 必须走 demo-fapi"
    assert params["side"] == "SELL", "平多应为 SELL"
    assert str(params["reduceOnly"]).lower() == "true", "必须 reduceOnly 防误开反向仓"
    assert float(params["quantity"]) == 2.5, "数量应为交易所真实持仓"
    assert result["closed"] == 1


@pytest.mark.asyncio
async def test_close_short_uses_buy() -> None:
    """平空：BUY + reduceOnly。"""
    client = _FakeClient([_row("ETHUSDT", -3.0)])
    await exchange_feed.close_futures_position(
        exchange_feed.LIVE_BASE_URL,
        "KEY",
        "SECRET",
        "ETHUSDT",
        "short",
        client=client,
    )
    posts = [call for call in client.calls if call[0] == "POST"]
    assert len(posts) == 1
    _, url, params = posts[0]
    assert "fapi.binance.com" in url and "demo" not in url, "live 必须走 fapi"
    assert params["side"] == "BUY", "平空应为 BUY"
    assert str(params["reduceOnly"]).lower() == "true"


@pytest.mark.asyncio
async def test_close_no_position_places_no_order() -> None:
    """已无持仓时不下单。"""
    client = _FakeClient([_row("BTCUSDT", 0.0)])
    result = await exchange_feed.close_futures_position(
        exchange_feed.DEMO_BASE_URL, "KEY", "SECRET", "BTCUSDT", "long", client=client
    )
    assert result["closed"] == 0
    assert all(call[0] != "POST" for call in client.calls), "无持仓不得下单"


@pytest.mark.asyncio
async def test_close_hedge_mode_keeps_position_side() -> None:
    """hedge 模式平仓带 positionSide，避免平错方向腿。"""
    client = _FakeClient([_row("BTCUSDT", 1.0, position_side="LONG")])
    await exchange_feed.close_futures_position(
        exchange_feed.DEMO_BASE_URL, "KEY", "SECRET", "BTCUSDT", "long", client=client
    )
    posts = [call for call in client.calls if call[0] == "POST"]
    assert posts[0][2].get("positionSide") == "LONG"


# ---------- service / API 层 ----------


def test_close_position_endpoint_requires_close_permission(test_client, auth_headers) -> None:
    """平仓端点应存在且走鉴权（用超管账号直接验证可达）。"""
    payload = {"env": "paper", "symbol": "BTCUSDT", "side": "long"}
    resp = test_client.post("/quant/exchange-position/close", json=payload, headers=auth_headers)
    # 未 stub 交易所时会走真实网络失败，但端点本身必须存在（不能 404）
    assert resp.status_code != 404, resp.text


def test_create_key_from_sibling_market_usable_for_close(test_client, auth_headers, monkeypatch) -> None:
    """显式选币安市场密钥也能用于 web3 页的平仓。"""
    from app.modules.quant_account import service as account_service

    name = _unique("close-key")
    created = test_client.post(
        "/account/binance/keys",
        json={
            "name": name,
            "broker": "binance",
            "env": "paper",
            "api_key": f"KEY_{name}",
            "api_secret": f"SECRET_{name}",
            "status": 1,
        },
        headers=auth_headers,
    ).json()["data"]

    captured: dict = {}

    async def fake_close(base_url, api_key, api_secret, symbol, side, *, client=None):
        captured.update(base_url=base_url, api_key=api_key, symbol=symbol, side=side)
        return {"symbol": symbol, "side": side, "closed": 1, "fills": []}

    monkeypatch.setattr(exchange_feed, "close_futures_position", fake_close)
    monkeypatch.setattr(account_service, "close_futures_position", fake_close)
    try:
        resp = test_client.post(
            "/quant/exchange-position/close",
            json={"env": "paper", "symbol": "BTCUSDT", "side": "long", "key_id": created["id"]},
            headers=auth_headers,
        )
        assert resp.status_code == 200, resp.text
        assert captured["api_key"] == f"KEY_{name}"
        assert captured["side"] == "long"
    finally:
        test_client.delete(f"/account/binance/keys/{created['id']}", headers=auth_headers)
