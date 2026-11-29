"""A股命令行契约测试：download-astock / backtest-astock 命令与参数。"""

from typer.testing import CliRunner

from app.modules.quant.cli import quant_cli

runner = CliRunner()


def test_astock_cli_commands_registered() -> None:
    """A股下载与回测命令已注册。"""
    result = runner.invoke(quant_cli, ["--help"])
    assert result.exit_code == 0, result.output
    assert "download-astock" in result.output
    assert "backtest-astock" in result.output


def test_download_astock_parameters() -> None:
    """下载命令暴露代码/周期/起止参数。"""
    result = runner.invoke(quant_cli, ["download-astock", "--help"])
    assert result.exit_code == 0, result.output
    for token in ("--symbol", "--interval", "--start", "--end"):
        assert token in result.output, f"download-astock 缺少参数 {token}"


def test_backtest_astock_parameters() -> None:
    """回测命令暴露数据集/策略/资金参数。"""
    result = runner.invoke(quant_cli, ["backtest-astock", "--help"])
    assert result.exit_code == 0, result.output
    for token in ("--dataset", "--strategy", "--cash", "--fee"):
        assert token in result.output, f"backtest-astock 缺少参数 {token}"
