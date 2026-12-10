"""CLI 回测/寻优/etc 与 API schema 对齐契约测试（P1）。

背景：CLI 的 backtest/run/live-create/import 命令与后端 Pydantic schema
存在字段缺失与默认值不一致；optimize 子命令缺失。本测试锁定：
- backtest/run 暴露 final_fill_basis/funding_rate/funding_interval_hours/dataset_ids
  字段，且 run 的 leverage 默认与 API (1.0) 一致；
- 新增 optimize 子命令，暴露与 QuantOptimizeSchema 对齐的参数；
- live-create 暴露 key_id / fee_rate / slippage / leverage / allow_short；
- import 暴露 market / description。
"""

from typer.testing import CliRunner

from app.modules.quant.cli import quant_cli

runner = CliRunner()


def _help(command: str) -> str:
    """返回指定子命令的帮助输出。"""
    result = runner.invoke(quant_cli, [command, "--help"])
    assert result.exit_code == 0, f"{command} --help 失败：{result.output}"
    return result.output


def test_backtest_exposes_aligned_fields() -> None:
    """backtest 命令暴露与 API 对齐的末根口径/资金费/多数据集参数。"""
    out = _help("backtest")
    for token in ("--final-fill-basis", "--funding-rate", "--funding-interval", "--dataset-ids"):
        assert token in out, f"backtest 缺少参数 {token}"


def test_backtest_passes_aligned_fields_into_schema(monkeypatch) -> None:
    """backtest 构造 QuantBacktestCreateSchema 时应透传对齐字段。"""
    import app.core.database as db_mod
    import app.modules.quant.backtest.service as bt_service

    captured: dict = {}

    class _FakeDb:
        """满足 async with 的最小数据库会话桩。"""

        async def __aenter__(self):
            """进入上下文返回自身。"""
            return self

        async def __aexit__(self, *args):
            """退出上下文。"""
            return None

    async def fake_create(params, *, db=None):
        """捕获构造出的 schema。"""
        captured["params"] = params

        class _Obj:
            """输出模型所需的最小桩对象。"""

            id = 1
            name = "x"
            strategy_name = "SmaCrossStrategy"
            symbol = "BTCUSDT"
            interval = "1h"
            market = "spot"
            initial_cash = 10000.0
            fee_rate = 0.001
            leverage = 1.0
            status = 1
            result = {}
            error = None
            started_time = None
            finished_time = None
            created_time = None

        return _Obj()

    monkeypatch.setattr(db_mod, "async_db_session", lambda: _FakeDb())
    monkeypatch.setattr(bt_service, "create_backtest", fake_create)
    result = runner.invoke(
        quant_cli,
        [
            "backtest", "--dataset", "1", "--strategy", "SmaCrossStrategy",
            "--final-fill-basis", "close", "--funding-rate", "0.001",
            "--funding-interval", "4", "--dataset-ids", "2", "--dataset-ids", "3",
        ],
    )
    assert result.exit_code == 0, result.output
    params = captured["params"]
    assert params.final_fill_basis == "close"
    assert params.funding_rate == 0.001
    assert params.funding_interval_hours == 4.0
    # schema 按 dataset_ids + dataset_id 顺序合并去重，关注集合而非顺序
    assert set(params.dataset_ids) == {1, 2, 3}


def test_run_exposes_aligned_fields() -> None:
    """run 命令暴露对齐字段，leverage 默认值与 API 一致。"""
    out = _help("run")
    for token in ("--final-fill-basis", "--funding-rate", "--funding-interval", "--dataset-ids"):
        assert token in out, f"run 缺少参数 {token}"
    assert "[default: 1.0]" in out, "run 的 leverage 默认值应为 1.0，与 API schema 对齐"


def test_optimize_command_exists_and_exposes_aligned_fields() -> None:
    """新增 optimize 子命令，参数与 QuantOptimizeSchema 对齐。"""
    result = runner.invoke(quant_cli, ["--help"])
    assert result.exit_code == 0, result.output
    assert "optimize" in result.output, "缺少 optimize 子命令"
    out = _help("optimize")
    for token in (
        "--dataset", "--strategy", "--mode", "--trials", "--seed",
        "--train-ratio", "--objective", "--cash", "--fee", "--slippage",
        "--leverage", "--final-fill-basis", "--funding-rate", "--interval",
    ):
        assert token in out, f"optimize 缺少参数 {token}"


def test_optimize_passes_fields_into_schema(monkeypatch) -> None:
    """optimize 应把所有字段按 QuantOptimizeSchema 透传给寻优服务。"""
    import app.core.database as db_mod
    import app.modules.quant.backtest.service as bt_service

    captured: dict = {}

    class _FakeDb:
        """满足 async with 的最小数据库会话桩。"""

        async def __aenter__(self):
            """进入上下文返回自身。"""
            return self

        async def __aexit__(self, *args):
            """退出上下文。"""
            return None

    async def fake_optimize(params, db=None):
        """捕获构造出的寻优 schema。"""
        captured["params"] = params
        return []

    monkeypatch.setattr(db_mod, "async_db_session", lambda: _FakeDb())
    monkeypatch.setattr(bt_service, "optimize_strategy", fake_optimize)
    result = runner.invoke(
        quant_cli,
        [
            "optimize", "--dataset", "7", "--strategy", "SmaCrossStrategy",
            "--mode", "random", "--trials", "5", "--seed", "7",
            "--train-ratio", "0.6", "--objective", "total_return",
            "--cash", "20000", "--fee", "0.002", "--slippage", "0.001",
            "--leverage", "3", "--final-fill-basis", "close",
            "--funding-rate", "0.0001", "--interval", "4",
        ],
    )
    assert result.exit_code == 0, result.output
    p = captured["params"]
    assert p.dataset_id == 7
    assert p.strategy_name == "SmaCrossStrategy"
    assert p.mode == "random"
    assert p.trials == 5
    assert p.seed == 7
    assert p.train_ratio == 0.6
    assert p.objective == "total_return"
    assert p.initial_cash == 20000.0
    assert p.fee_rate == 0.002
    assert p.slippage == 0.001
    assert p.leverage == 3.0
    assert p.final_fill_basis == "close"
    assert p.funding_rate == 0.0001
    assert p.funding_interval_hours == 4.0


def test_live_create_exposes_schema_fields() -> None:
    """live-create 暴露 schema 中已支持的字段。"""
    out = _help("live-create")
    for token in ("--key-id", "--fee", "--slippage", "--leverage", "--allow-short"):
        assert token in out, f"live-create 缺少参数 {token}"


def test_import_exposes_market_and_description() -> None:
    """import 命令暴露 market/description 参数。"""
    out = _help("import")
    for token in ("--market", "--description"):
        assert token in out, f"import 缺少参数 {token}"


def test_import_passes_market_and_description_into_schema(monkeypatch) -> None:
    """import 应把 market/description 透传给 QuantDataImportSchema。"""
    import app.core.database as db_mod
    import app.modules.quant.data.service as data_service

    captured: dict = {}

    class _FakeDb:
        """满足 async with 的最小数据库会话桩。"""

        async def __aenter__(self):
            """进入上下文返回自身。"""
            return self

        async def __aexit__(self, *args):
            """退出上下文。"""
            return None

    async def fake_import(params, *, db=None):
        """捕获构造出的导入 schema。"""
        captured["params"] = params
        return {}

    monkeypatch.setattr(db_mod, "async_db_session", lambda: _FakeDb())
    monkeypatch.setattr(data_service, "import_local_csv", fake_import)
    result = runner.invoke(
        quant_cli,
        [
            "import", "user_data/data/binance/BTCUSDT_1h.csv",
            "--symbol", "BTC/USDT", "--interval", "1h",
            "--market", "futures", "--description", "cli-align",
        ],
    )
    assert result.exit_code == 0, result.output
    p = captured["params"]
    assert p.market == "futures"
    assert p.description == "cli-align"


def test_live_create_passes_schema_fields(monkeypatch) -> None:
    """live-create 应把 key_id/fee/slippage/leverage/allow_short 透传给 schema。"""
    import app.core.database as db_mod
    import app.modules.quant.runtime.service as runtime_service

    captured: dict = {}

    class _FakeDb:
        """满足 async with 的最小数据库会话桩。"""

        async def __aenter__(self):
            """进入上下文返回自身。"""
            return self

        async def __aexit__(self, *args):
            """退出上下文。"""
            return None

    class _FakeOut:
        """输出模型最小桩。"""

        def model_dump(self, *, mode="json"):
            """返回空字典。"""
            return {}

    async def fake_create(params, *, db=None):
        """捕获构造出的 live schema。"""
        captured["params"] = params
        return object()

    monkeypatch.setattr(db_mod, "async_db_session", lambda: _FakeDb())
    monkeypatch.setattr(runtime_service, "create_live_strategy", fake_create)
    monkeypatch.setattr(runtime_service, "to_out", lambda obj: _FakeOut())
    result = runner.invoke(
        quant_cli,
        [
            "live-create", "--name", "cli-live", "--strategy", "SmaCrossStrategy",
            "--symbol", "BTC/USDT", "--interval", "1h",
            "--fee", "0.002", "--slippage", "0.001", "--leverage", "5",
            "--no-allow-short", "--key-id", "9",
        ],
    )
    assert result.exit_code == 0, result.output
    p = captured["params"]
    assert p.key_id == 9
    assert p.fee_rate == 0.002
    assert p.slippage == 0.001
    assert p.leverage == 5.0
    assert p.allow_short is False
