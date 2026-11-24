"""三市场交易所密钥与持仓管理回归测试。

覆盖：
    1. 密钥明文加密落库、列表/详情只返回 has_* 标志
    2. 三个市场的密钥与持仓互相隔离
    3. 更新时空字符串清空密钥、null 表示不改
    4. 持仓 CRUD 与数量校验
"""

import asyncio
import uuid

from sqlalchemy import select

from app.core.database import async_db_session
from app.modules.quant_account.model import QuantExchangeKeyModel, QuantPositionModel


def _unique(prefix: str) -> str:
    """生成唯一的测试名称，避免测试间互相污染。"""
    return f"ut-{prefix}-{uuid.uuid4().hex[:8]}"


def _data(resp):
    """断言成功响应并取出 data 字段。"""
    assert resp.status_code == 200, resp.text
    return resp.json()["data"]


def _create_key(test_client, auth_headers, market_path: str, name: str, **extra):
    """创建一条交易所密钥。"""
    body = {"name": name, "broker": "binance", "api_key": "KEY_PLAIN_123", "api_secret": "SECRET_PLAIN_456", "status": 1, "env": "paper", **extra}
    return _data(test_client.post(f"{market_path}/keys", json=body, headers=auth_headers))


def test_key_is_encrypted_at_rest_and_masked_in_response(test_client, auth_headers) -> None:
    """密钥明文不得出现在响应里，数据库里必须是密文。"""
    name = _unique("key")
    created = _create_key(test_client, auth_headers, "/quant", name)

    assert created["has_api_key"] is True
    assert created["has_api_secret"] is True
    assert "api_key" not in created or not created["api_key"]
    assert "api_secret" not in created or not created["api_secret"]

    async def check_db() -> None:
        async with async_db_session() as db:
            row = (await db.execute(select(QuantExchangeKeyModel).where(QuantExchangeKeyModel.name == name))).scalar_one_or_none()
            assert row is not None
            assert row.api_key and row.api_key != "KEY_PLAIN_123"
            assert row.api_secret and row.api_secret != "SECRET_PLAIN_456"
            await db.delete(row)
            await db.commit()

    try:
        asyncio.run(check_db())
    finally:
        test_client.delete(f"/quant/keys/{created['id']}", headers=auth_headers)


def test_key_update_empty_clears_and_null_keeps(test_client, auth_headers) -> None:
    """更新时空字符串清空密钥，未传/None 保留原密钥。"""
    name = _unique("key")
    created = _create_key(test_client, auth_headers, "/quant", name)
    key_id = created["id"]
    try:
        kept = _data(test_client.patch(f"/quant/keys/{key_id}", json={"name": name + "-renamed"}, headers=auth_headers))
        assert kept["has_api_key"] is True, "未传密钥应保持原值"

        cleared = _data(test_client.patch(f"/quant/keys/{key_id}", json={"api_key": ""}, headers=auth_headers))
        assert cleared["has_api_key"] is False, "空字符串应清空密钥"
        assert cleared["has_api_secret"] is True, "另一个密钥不受影响"
    finally:
        test_client.delete(f"/quant/keys/{key_id}", headers=auth_headers)


def test_markets_are_isolated(test_client, auth_headers) -> None:
    """web3 创建的密钥/持仓不应出现在 A股与期货列表里。"""
    key_name = _unique("key")
    symbol = _unique("SYM")
    key = _create_key(test_client, auth_headers, "/quant", key_name)
    pos = _data(
        test_client.post(
            "/quant/positions",
            json={"symbol": symbol, "direction": "long", "qty": 2.5, "avg_price": 10.0},
            headers=auth_headers,
        )
    )
    try:
        for market in ("/quant-astock", "/quant-futures"):
            key_ids = [item["id"] for item in _data(test_client.get(f"{market}/keys", headers=auth_headers))]
            pos_ids = [item["id"] for item in _data(test_client.get(f"{market}/positions", headers=auth_headers))]
            assert key["id"] not in key_ids
            assert pos["id"] not in pos_ids
    finally:
        test_client.delete(f"/quant/keys/{key['id']}", headers=auth_headers)
        test_client.delete(f"/quant/positions/{pos['id']}", headers=auth_headers)


def test_position_crud_and_quantity_validation(test_client, auth_headers) -> None:
    """持仓可增删改查，数量必须为正。"""
    symbol = _unique("SYM")
    created = _data(
        test_client.post(
            "/quant-futures/positions",
            json={"symbol": symbol, "direction": "short", "qty": 3.0, "avg_price": 4200.0, "description": "ut"},
            headers=auth_headers,
        )
    )
    try:
        assert created["symbol"] == symbol
        assert created["direction"] == "short"
        updated = _data(
            test_client.patch(
                f"/quant-futures/positions/{created['id']}",
                json={"qty": 1.5, "avg_price": 4300.0},
                headers=auth_headers,
            )
        )
        assert updated["qty"] == 1.5
        bad = test_client.patch(f"/quant-futures/positions/{created['id']}", json={"qty": -1}, headers=auth_headers)
        assert bad.status_code == 422, "负数量应被 Schema 拒绝"
    finally:
        test_client.delete(f"/quant-futures/positions/{created['id']}", headers=auth_headers)


def test_key_market_validation(test_client, auth_headers) -> None:
    """broker 必须与所选市场匹配（web3=binance、astock=xtp、futures=ctp）。"""
    resp = test_client.post(
        "/quant-astock/keys",
        json={"name": _unique("key"), "broker": "binance", "api_key": "x", "api_secret": "y"},
        headers=auth_headers,
    )
    assert resp.status_code == 422, "A股市场不应接受 binance 作为 broker"


def test_models_exist_with_market_column() -> None:
    """两张表都必须带 market 列，用于三市场隔离。"""
    assert "market" in QuantExchangeKeyModel.__table__.columns
    assert "market" in QuantPositionModel.__table__.columns


def test_key_env_field_roundtrip(test_client, auth_headers) -> None:
    """密钥必须显式声明类型（paper-模拟盘 / live-实盘），响应原样返回，更新可改。"""
    name = _unique("key")
    created = _create_key(test_client, auth_headers, "/quant", name, env="live")
    try:
        assert created["env"] == "live", "新增时声明的类型必须原样返回"

        updated = _data(test_client.patch(f"/quant/keys/{created['id']}", json={"env": "paper"}, headers=auth_headers))
        assert updated["env"] == "paper", "更新必须能改类型"
    finally:
        test_client.delete(f"/quant/keys/{created['id']}", headers=auth_headers)


def test_key_create_requires_env(test_client, auth_headers) -> None:
    """创建密钥必须显式给出类型，不允许隐式默认（避免实盘密钥被误标成模拟盘）。"""
    body = {"name": _unique("key"), "broker": "binance", "api_key": "K", "api_secret": "S", "status": 1}
    resp = test_client.post("/quant/keys", json=body, headers=auth_headers)
    assert resp.status_code == 422, resp.text


def test_key_rejects_unknown_env(test_client, auth_headers) -> None:
    """类型只接受 paper / live。"""
    body = {"name": _unique("key"), "broker": "binance", "api_key": "K", "api_secret": "S", "status": 1, "env": "testnet"}
    resp = test_client.post("/quant/keys", json=body, headers=auth_headers)
    assert resp.status_code == 422, resp.text
