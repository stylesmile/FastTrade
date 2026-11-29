"""命令行“一键下载并回测”能力的契约测试。

项目原有 download 与 backtest 是两个分离命令，必须先记下数据集 ID 再回测。
本测试要求新增 run 命令：给定交易对/周期/策略/市场，一次调用完成
下载 → 登记数据集 → 回测 → 输出关键指标。
"""

from typer.testing import CliRunner

from app.modules.quant.cli import quant_cli

runner = CliRunner()


def test_quant_cli_has_run_command() -> None:
    """quant 命令组应提供 run（下载并回测）子命令。"""
    result = runner.invoke(quant_cli, ["--help"])
    assert result.exit_code == 0, result.output
    assert "run" in result.output, "缺少下载并回测的 run 命令"


def test_quant_run_command_parameters() -> None:
    """run 命令应暴露策略、交易对、周期、市场与杠杆等关键参数。"""
    result = runner.invoke(quant_cli, ["run", "--help"])
    assert result.exit_code == 0, result.output
    for token in ("--symbol", "--interval", "--strategy", "--market", "--leverage", "--days"):
        assert token in result.output, f"run 命令缺少参数 {token}"


def test_quant_run_command_rejects_unknown_strategy() -> None:
    """未知策略应给出明确失败而不是静默成功。"""
    result = runner.invoke(
        quant_cli,
        ["run", "--symbol", "BTC/USDT", "--interval", "1h", "--strategy", "不存在的策略", "--days", "30"],
    )
    assert "失败" in result.output or "未找到策略" in result.output or "error" in result.output.lower()
