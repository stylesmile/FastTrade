"""A股回测禁空契约测试。

背景：A股是现货市场，模拟盘/实盘实例 allow_short 默认 False（MarketLiveCreateSchema）。
但 quant_market.service.create_backtest 调用 run_backtest 时未传 allow_short，
引擎默认 True——导致同一策略回测能开空、模拟盘/实盘却开不了，口径不一致。
文档 docs/astock/03-回测.md 明确写"A股现货默认禁空"，代码应与之对齐。
"""

from app.modules.quant_market.schema import MarketBacktestCreateSchema


def test_backtest_schema_has_allow_short_field() -> None:
    """回测请求 schema 应提供 allow_short；None 表示按市场推断。"""
    params = MarketBacktestCreateSchema(dataset_id=1, strategy_name="SmaCrossStrategy")
    assert hasattr(params, "allow_short"), "回测 schema 缺少 allow_short 字段"
    assert params.allow_short is None, f"未指定时应按市场推断（None），实际 {params.allow_short}"


def test_backtest_schema_allow_short_can_be_overridden() -> None:
    """显式传值应生效（期货 True / A股强制 False 均可表达）。"""
    assert MarketBacktestCreateSchema(dataset_id=1, strategy_name="X", allow_short=True).allow_short is True
    assert MarketBacktestCreateSchema(dataset_id=1, strategy_name="X", allow_short=False).allow_short is False


def test_create_backtest_passes_allow_short_to_engine(test_client, auth_headers, monkeypatch) -> None:
    """A股回测必须把禁空口径传给引擎（端到端：回测记录 result 不含做空成交）。"""

    captured: dict = {}
    import app.modules.quant_market.service as svc

    original = svc.run_backtest

    def fake_run(candles, cls, **kwargs):
        captured.update(kwargs)
        return {"candle_count": len(candles), "trades": [], "total_return": 0.0}

    monkeypatch.setattr(svc, "run_backtest", fake_run)
    try:
        resp = test_client.post(
            "/quant-astock/import",
            json={"file_path": "user_data/data/astock/600519.SH_1h.csv", "symbol": "600519.SH", "interval": "1h"},
            headers=auth_headers,
        )
        assert resp.status_code == 200, resp.text
        dataset_id = resp.json()["data"].get("dataset_id") or resp.json()["data"].get("id")
        resp = test_client.post(
            "/quant-astock/backtest",
            json={"dataset_id": dataset_id, "strategy_name": "SmaCrossStrategy", "initial_cash": 10000},
            headers=auth_headers,
        )
        assert resp.status_code == 200, resp.text
        assert captured.get("allow_short") is False, f"A股回测应传 allow_short=False，实际 {captured.get('allow_short')}"
    finally:
        monkeypatch.setattr(svc, "run_backtest", original)
