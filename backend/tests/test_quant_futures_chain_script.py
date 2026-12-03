"""期货合约端到端脚本测试：下载 → 回测 → 模拟盘 → 实盘（dry-run）。

覆盖币安 U 本位合约（`--market futures`，走 web3 CLI/API）与 CTP 期货
（`/quant-futures`，本地 CSV 导入）两条"期货"链路。

所有外部网络通过 monkeypatch `fetch_rows` mock，实例一律 paper 或
live+dry_run，绝不真实下单。可直接运行：

    cd backend
    uv run pytest tests/test_quant_futures_chain_script.py -q --tb=short
"""

import uuid
from datetime import UTC, datetime, timedelta

from app.config.path_conf import QUANT_DATA_DIR, QUANT_FUTURES_DIR


def _unique(prefix: str) -> str:
    """生成唯一名称，避免测试间污染。"""
    return f"ut-{prefix}-{uuid.uuid4().hex[:8]}"


def _data(resp):
    """断言成功并取 data。"""
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body.get("success", True), body
    return body["data"]


def _candle_rows(count: int) -> list[dict]:
    """生成确定性合法 OHLCV 行（毫秒时间戳）供下载 mock 使用。"""
    base = datetime(2024, 1, 1, tzinfo=UTC)
    return [
        {
            "date": (base + timedelta(hours=i)).isoformat(),
            "open": 100.0 + i,
            "high": 101.0 + i,
            "low": 99.0 + i,
            "close": 100.5 + i,
            "volume": 1000.0,
        }
        for i in range(count)
    ]


def _dataset_id(obj) -> int:
    """从导入响应中取数据集 ID。"""
    for key in ("dataset_id", "id"):
        if obj.get(key) is not None:
            return int(obj[key])
    raise AssertionError(f"响应缺少数据集 ID：{obj}")


# ---------------------------------------------------------------------------
# 链路一：币安 U 本位合约（web3 /quant），下载 → 回测 → 模拟盘 → 实盘(dry-run)
# ---------------------------------------------------------------------------
def test_binance_futures_chain(test_client, auth_headers, monkeypatch) -> None:
    """合约链路：POST /quant/data/download(market=futures) → 回测 → paper tick → live(dry_run) tick。"""
    from app.modules.quant.data import binance_download as bd
    from app.modules.quant.data import service as data_service
    from app.modules.quant.execution import exchange as exch
    from app.modules.quant.execution import runner as exec_runner
    from app.modules.quant.strategy.api import Candle

    async def fake_fetch_rows(*args, **kwargs):
        """mock 下载器：返回确定性合约 K 线，不访问网络。"""
        return bd.FetchResult(rows=_candle_rows(60), requests=1)

    async def fake_fetch_klines_async(symbol, interval, limit=300):
        """mock 行情拉取：返回确定性离线 K 线，避免 tick 访问币安实时行情。"""
        rows = _candle_rows(max(int(limit or 60), 60))
        out = [Candle(r["date"], r["open"], r["high"], r["low"], r["close"], r["volume"]) for r in rows]
        out[-1] = Candle(
            date=(datetime.now(UTC) + timedelta(hours=1)).isoformat(),
            open=out[-1].close, high=out[-1].close + 1,
            low=out[-1].close - 1, close=out[-1].close + 0.5, volume=1000.0,
        )
        return out

    monkeypatch.setattr(bd, "fetch_rows", fake_fetch_rows)
    monkeypatch.setattr(data_service, "fetch_rows", fake_fetch_rows)
    monkeypatch.setattr(exch, "fetch_klines_async", fake_fetch_klines_async)
    monkeypatch.setattr(exec_runner, "fetch_klines_async", fake_fetch_klines_async)

    # 使用合成交易对，避免 mock 数据合并进真实 BTCUSDT 数据文件（测试隔离）
    symbol = f"ZZTEST{uuid.uuid4().hex[:6].upper()}USDT"
    # 下载目标路径（合约写入 binance/futures/），测试后清理，避免污染真实数据
    dl_file = QUANT_DATA_DIR / "binance" / "futures" / f"{symbol}_1h.csv"
    instance_ids: list[int] = []
    try:
        # 1) 下载（合约市场，mock 网络）
        dl = _data(test_client.post(
            "/quant/data/download",
            json={"symbol": symbol, "interval": "1h", "source": "api", "market": "futures", "days": 30},
            headers=auth_headers,
        ))
        dataset_id = _dataset_id(dl)
        assert dl.get("market") == "futures"
        assert dl.get("row_count", 0) >= 60

        # 2) 回测（合约，带杠杆）
        bt = _data(test_client.post(
            "/quant/backtest/run",
            json={
                "dataset_ids": [dataset_id],
                "strategy_name": "SmaCrossStrategy",
                "initial_cash": 10000,
                "leverage": 10,
            },
            headers=auth_headers,
        ))
        assert isinstance(bt, list) and bt

        # 3) paper 实例 + tick（离线数据文件避免行情网络）
        for mode in ("paper", "live"):
            inst = _data(test_client.post(
                "/quant/live/create",
                json={
                    "name": _unique(f"btc-fut-{mode}"),
                    "mode": mode,
                    "strategy_name": "SmaCrossStrategy",
                    "symbol": "BTC/USDT",  # tick 需真实交易对拉行情；合成 symbol 仅用于下载避免数据污染
                    "interval": "1h",
                    "dry_run": True,
                    "leverage": 10,
                },
                headers=auth_headers,
            ))
            instance_ids.append(inst["id"])
            _data(test_client.post(f"/quant/live/tick/{inst['id']}", json={}, headers=auth_headers))
    finally:
        for iid in instance_ids:
            test_client.post(f"/quant/live/stop/{iid}", headers=auth_headers)
            test_client.delete(f"/quant/live/delete/{iid}", headers=auth_headers)
        dl_file.unlink(missing_ok=True)  # 清理 mock 下载产生的合成数据文件


# ---------------------------------------------------------------------------
# 链路二：CTP 期货（/quant-futures），本地 CSV 导入 → 回测 → paper → live(dry_run)
# ---------------------------------------------------------------------------
def test_ctp_futures_chain(test_client, auth_headers) -> None:
    """CTP 期货链路：导入 CSV → 回测 → paper tick → live(dry_run) tick。"""
    # 合成代码，避免导入合并进真实 rb2410.SHFE 数据文件（测试隔离）
    symbol = f"ZZ{uuid.uuid4().hex[:6].upper()}.SHFE"
    csv_path = QUANT_FUTURES_DIR / f"e2e_{uuid.uuid4().hex[:8]}.csv"
    # 导入会按 symbol 写 {symbol}_1h.csv，测试结束一并清理
    imported_file = QUANT_FUTURES_DIR / f"{symbol}_1h.csv"
    csv_path.parent.mkdir(parents=True, exist_ok=True)
    rows = _candle_rows(40)
    csv_path.write_text(
        "date,open,high,low,close,volume\n"
        + "\n".join(
            f"{r['date']},{r['open']},{r['high']},{r['low']},{r['close']},{r['volume']}" for r in rows
        )
        + "\n",
        encoding="utf-8",
    )
    created_ids: list[int] = []
    try:
        # 1) 导入
        imported = _data(test_client.post(
            "/quant-futures/import",
            json={"file_path": str(csv_path), "symbol": symbol, "interval": "1h", "source": "local"},
            headers=auth_headers,
        ))
        dataset_id = _dataset_id(imported)

        # 2) 回测
        bt = _data(test_client.post(
            "/quant-futures/backtest",
            json={"dataset_id": dataset_id, "strategy_name": "SmaCrossStrategy", "initial_cash": 100000},
            headers=auth_headers,
        ))
        assert bt is not None

        # 3) paper + live(dry_run) 实例 + tick（显式价格离线驱动）
        for mode in ("paper", "live"):
            inst = _data(test_client.post(
                "/quant-futures/live",
                json={
                    "name": _unique(f"ctp-{mode}"),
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
                f"/quant-futures/live/{inst['id']}/tick",
                json={"reason": "script-test", "price": 100.5},
                headers=auth_headers,
            ))
    finally:
        csv_path.unlink(missing_ok=True)
        imported_file.unlink(missing_ok=True)
