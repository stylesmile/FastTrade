"""三市场端到端教程链路测试：导入 → 回测 → 模拟盘 → 实盘。

覆盖 web3 / A股 / 期货三个市场的完整操作链（通过 HTTP API），
验证教程中写的每个端点真实可用。所有实例一律用 paper 或 live+dry_run，
配合离线 CSV 提供价格，绝不发起真实下单或依赖外部行情网络。

对应教程：docs/web3/、docs/astock/、docs/futures/。
"""

import uuid
from datetime import UTC, datetime, timedelta

from app.config.path_conf import QUANT_ASTOCK_DIR, QUANT_DATA_DIR, QUANT_FUTURES_DIR


def _unique(prefix: str) -> str:
    """生成唯一名称，避免测试间污染。"""
    return f"ut-{prefix}-{uuid.uuid4().hex[:8]}"


def _data(resp):
    """断言成功并取 data。"""
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body.get("success", True), body
    return body["data"]


def _write_csv(path) -> None:
    """写 40 根确定性合法 OHLCV K 线（ISO8601 UTC）。"""
    path.parent.mkdir(parents=True, exist_ok=True)
    base = datetime(2024, 1, 1, tzinfo=UTC)
    lines = ["date,open,high,low,close,volume"]
    for i in range(40):
        ts = (base + timedelta(hours=i)).isoformat()
        lines.append(f"{ts},{100 + i},{101 + i},{99 + i},{100.5 + i},1000")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def _dataset_id(obj) -> int:
    """从导入响应中取数据集 ID，兼容多种字段名。"""
    for key in ("dataset_id", "id"):
        if obj.get(key) is not None:
            return int(obj[key])
    raise AssertionError(f"导入响应缺少数据集 ID：{obj}")


# ---------------------------------------------------------------------------
# web3（币安）：导入 → 回测 → 模拟盘 → 实盘（dry-run）
# ---------------------------------------------------------------------------
def test_web3_e2e_chain(test_client, auth_headers, monkeypatch) -> None:
    """web3 链路：导入数据 → 回测 → paper 实例 tick → live(dry-run) 实例 tick。

    tick 用 monkeypatch 注入离线 K 线，避免依赖币安实时行情（网络超时会让测试随机失败）。
    """
    from app.modules.quant.execution import exchange as exch
    from app.modules.quant.execution import runner as exec_runner
    from app.modules.quant.strategy.api import Candle

    async def fake_fetch_klines_async(symbol, interval, limit=300):
        """返回确定性离线 K 线：最后一根未收盘，供 next_open 口径撮合。"""
        base = datetime(2024, 1, 1, tzinfo=UTC)
        out = []
        for i in range(max(int(limit or 60), 60)):
            close = 100.5 + i
            out.append(Candle(
                date=(base + timedelta(hours=i)).isoformat(),
                open=100.0 + i,
                high=101.0 + i,
                low=99.0 + i,
                close=close,
                volume=1000.0,
            ))
        # 末根标成"正在形成"（未来时间），让 _resolve_signal_and_price 按 next_open 成交
        out[-1] = Candle(
            date=(datetime.now(UTC) + timedelta(hours=1)).isoformat(),
            open=out[-1].close,
            high=out[-1].close + 1,
            low=out[-1].close - 1,
            close=out[-1].close + 0.5,
            volume=1000.0,
        )
        return out

    monkeypatch.setattr(exch, "fetch_klines_async", fake_fetch_klines_async)
    monkeypatch.setattr(exec_runner, "fetch_klines_async", fake_fetch_klines_async)

    csv_path = QUANT_DATA_DIR / f"e2e_{uuid.uuid4().hex[:8]}.csv"
    _write_csv(csv_path)
    # 合成交易对，避免测试导入污染真实 BTCUSDT 数据集
    symbol = f"ZZTEST{uuid.uuid4().hex[:6].upper()}USDT"
    imported_file = QUANT_DATA_DIR / f"local_{symbol}_1h.csv"
    instance_ids: list[int] = []
    try:
        # 1) 导入（路径须相对项目根，落在允许目录内）
        from app.config.path_conf import PROJECT_ROOT

        imported = _data(test_client.post(
            "/quant/data/import",
            json={
                "file_path": str(csv_path.relative_to(PROJECT_ROOT)),
                "symbol": symbol,
                "interval": "1h",
                "source": "local",
            },
            headers=auth_headers,
        ))
        dataset_id = _dataset_id(imported)

        # 2) 回测
        bt = _data(test_client.post(
            "/quant/backtest/run",
            json={"dataset_ids": [dataset_id], "strategy_name": "SmaCrossStrategy", "initial_cash": 10000},
            headers=auth_headers,
        ))
        assert isinstance(bt, list) and bt, f"回测未返回记录：{bt}"

        # 3) paper 实例 + tick（离线数据文件避免行情网络）
        paper = _data(test_client.post(
            "/quant/live/create",
            json={
                "name": _unique("web3-paper"),
                "mode": "paper",
                "strategy_name": "SmaCrossStrategy",
                "symbol": "BTC/USDT",  # tick 需真实交易对才能拉到行情；合成 symbol 仅用于导入/回测避免数据污染
                "interval": "1h",
                "dry_run": True,
            },
            headers=auth_headers,
        ))
        instance_ids.append(paper["id"])
        _data(test_client.post(f"/quant/live/tick/{paper['id']}", json={}, headers=auth_headers))

        # 4) live 实例（dry_run=true，不下真实单）+ tick
        live = _data(test_client.post(
            "/quant/live/create",
            json={
                "name": _unique("web3-live"),
                "mode": "live",
                "strategy_name": "SmaCrossStrategy",
                "symbol": "BTC/USDT",  # 同上：tick 需真实交易对
                "interval": "1h",
                "dry_run": True,
            },
            headers=auth_headers,
        ))
        instance_ids.append(live["id"])
        _data(test_client.post(f"/quant/live/tick/{live['id']}", json={}, headers=auth_headers))
    finally:
        for iid in instance_ids:
            test_client.post(f"/quant/live/stop/{iid}", headers=auth_headers)
            test_client.delete(f"/quant/live/delete/{iid}", headers=auth_headers)
        csv_path.unlink(missing_ok=True)
        imported_file.unlink(missing_ok=True)


# ---------------------------------------------------------------------------
# A股 / 期货：导入 → 回测 → 模拟盘 → 实盘（dry_run）
# ---------------------------------------------------------------------------
def _market_e2e(test_client, auth_headers, market: str) -> None:
    """A股/期货链路：导入 CSV → 回测 → paper tick → live(dry_run) tick。"""
    prefix = f"/quant-{market}"
    # 合成代码，避免 mock/测试 CSV 合并进真实数据集文件（测试隔离）
    suffix = "SH" if market == "astock" else "SHFE"
    symbol = f"ZZ{uuid.uuid4().hex[:6].upper()}.{suffix}"
    data_dir = QUANT_ASTOCK_DIR if market == "astock" else QUANT_FUTURES_DIR

    csv_path = data_dir / f"e2e_{uuid.uuid4().hex[:8]}.csv"
    imported_file = data_dir / f"{symbol}_1h.csv"
    _write_csv(csv_path)
    created_ids: list[int] = []
    try:
        # 1) 导入
        imported = _data(test_client.post(
            f"{prefix}/import",
            json={"file_path": str(csv_path), "symbol": symbol, "interval": "1h", "source": "local"},
            headers=auth_headers,
        ))
        dataset_id = _dataset_id(imported)

        # 2) 回测
        bt = _data(test_client.post(
            f"{prefix}/backtest",
            json={"dataset_id": dataset_id, "strategy_name": "SmaCrossStrategy", "initial_cash": 10000},
            headers=auth_headers,
        ))
        assert bt is not None

        # 3) paper 实例 + tick；broker_config.prices 提供初始价，离线 CSV 供后续取价
        for mode in ("paper", "live"):
            inst = _data(test_client.post(
                f"{prefix}/live",
                json={
                    "name": _unique(f"{market}-{mode}"),
                    "mode": mode,
                    "strategy_name": "SmaCrossStrategy",
                    "symbol": symbol,
                    "interval": "1h",
                    "dry_run": True,
                    "broker_config": {"prices": {symbol: 100.5}},
                },
                headers=auth_headers,
            ))
            created_ids.append(inst["id"])
            _data(test_client.post(
                f"{prefix}/live/{inst['id']}/tick",
                json={"reason": "e2e", "price": 100.5},
                headers=auth_headers,
            ))
    finally:
        csv_path.unlink(missing_ok=True)
        imported_file.unlink(missing_ok=True)


def test_astock_e2e_chain(test_client, auth_headers) -> None:
    """A股完整链路。"""
    _market_e2e(test_client, auth_headers, "astock")


def test_futures_e2e_chain(test_client, auth_headers) -> None:
    """期货完整链路。"""
    _market_e2e(test_client, auth_headers, "futures")
