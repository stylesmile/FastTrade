"""期货回测/模拟盘杠杆一致性缺口测试。

背景：web3 合约回测支持 leverage（保证金/强平），但 /quant-futures 的
MarketBacktestCreateSchema 没有 leverage 字段，且 create_backtest 调用
run_backtest 时不传 leverage，导致期货回测永远是 1 倍全额，无法验证杠杆、
维持保证金与强平。这与 web3 三模式一致性目标冲突。

本测试锁定：期货回测 Schema 接受 leverage，且结果中体现杠杆口径。
"""

from app.modules.quant_market.schema import MarketBacktestCreateSchema


def test_futures_backtest_schema_accepts_leverage() -> None:
    """期货回测 Schema 应支持 leverage（与 web3 合约一致）。"""
    params = MarketBacktestCreateSchema(
        dataset_id=1,
        strategy_name="SmaCrossStrategy",
        leverage=10.0,
    )
    assert params.leverage == 10.0
    assert MarketBacktestCreateSchema(dataset_id=1, strategy_name="x").leverage == 1.0


def test_futures_backtest_api_uses_leverage(test_client, auth_headers) -> None:
    """通过 /quant-futures/backtest 提交 leverage=10，结果中应体现该杠杆口径。"""
    import uuid
    from datetime import UTC, datetime, timedelta

    from app.config.path_conf import QUANT_FUTURES_DIR

    symbol = "rb2410.SHFE"
    csv_path = QUANT_FUTURES_DIR / f"lev_{uuid.uuid4().hex[:8]}.csv"
    csv_path.parent.mkdir(parents=True, exist_ok=True)
    base = datetime(2024, 1, 1, tzinfo=UTC)
    lines = ["date,open,high,low,close,volume"]
    for i in range(40):
        ts = (base + timedelta(hours=i)).isoformat()
        lines.append(f"{ts},{100+i},{101+i},{99+i},{100.5+i},1000")
    csv_path.write_text("\n".join(lines) + "\n", encoding="utf-8")

    try:
        imported = test_client.post(
            "/quant-futures/import",
            json={"file_path": str(csv_path), "symbol": symbol, "interval": "1h"},
            headers=auth_headers,
        )
        assert imported.status_code == 200, imported.text
        dataset_id = imported.json()["data"]["id"]

        resp = test_client.post(
            "/quant-futures/backtest",
            json={"dataset_id": dataset_id, "strategy_name": "SmaCrossStrategy", "leverage": 10.0},
            headers=auth_headers,
        )
        assert resp.status_code == 200, resp.text
        result = resp.json()["data"].get("result") or {}
        assert result.get("leverage") == 10.0, f"回测结果未体现杠杆：{result}"
    finally:
        csv_path.unlink(missing_ok=True)
