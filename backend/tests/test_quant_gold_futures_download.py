"""黄金期货数据下载器测试（COMEX 黄金主连，东方财富数据源）。

覆盖：
1. 东方财富 K 线行解析（字段顺序 date,open,close,high,low,volume → 标准 OHLCV）
2. 非法行容错
3. 4 个黄金期货策略的自动发现与命名格式 futures_00N_*
"""

from app.modules.quant.data.gold_futures_download import (
    GOLD_SYMBOL,
    parse_kline_line,
    parse_payload,
)


def test_parse_kline_line_standard() -> None:
    """东方财富字段顺序是 date,open,close,high,low,volume，需转成标准 OHLCV。"""
    row = parse_kline_line("2026-01-02,4340.0,4341.9,4414.8,4319.7,149435")
    assert str(row["date"]).startswith("2026-01-02")
    assert row["open"] == 4340.0
    assert row["high"] == 4414.8  # 第 4 字段才是 high
    assert row["low"] == 4319.7  # 第 5 字段是 low
    assert row["close"] == 4341.9  # 第 3 字段是 close
    assert row["volume"] == 149435.0


def test_parse_kline_line_iso_date() -> None:
    """日期补成 ISO8601 UTC，便于 load_candles 统一解析。"""
    row = parse_kline_line("2026-01-02,1,2,3,0.5,100")
    assert row["date"].startswith("2026-01-02T")


def test_parse_kline_line_invalid_returns_none() -> None:
    """字段不足或非法数值应返回 None，不抛异常。"""
    assert parse_kline_line("") is None
    assert parse_kline_line("bad,row") is None
    assert parse_kline_line("2026-01-02,NaN,x,3,0.5,100") is None


def test_parse_payload_skips_bad_rows() -> None:
    """整批解析跳过坏行，保留合法行。"""
    lines = [
        "2026-01-02,4340.0,4341.9,4414.8,4319.7,149435",
        "broken",
        "2026-01-05,4368.3,4459.7,4467.6,4354.6,207130",
    ]
    rows = parse_payload(lines)
    assert len(rows) == 2
    assert rows[0]["date"].startswith("2026-01-02")
    assert rows[1]["close"] == 4459.7


def test_gold_symbol() -> None:
    """黄金主连数据标识符固定。"""
    assert GOLD_SYMBOL == "GC00Y"


def test_download_gold_cli_registered() -> None:
    """download-gold 子命令应注册，且默认回溯 7 年。"""
    from typer.testing import CliRunner

    from app.modules.quant.cli import quant_cli

    result = CliRunner().invoke(quant_cli, ["download-gold", "--help"])
    assert result.exit_code == 0, result.output
    assert "--years" in result.output and "7" in result.output, "缺少 --years 参数或默认年数不是 7"


def test_four_gold_strategies_discovered() -> None:
    """4 个黄金期货策略应以 futures_00N_ 前缀被自动发现。"""
    from app.config.path_conf import QUANT_STRATEGY_DIR
    from app.modules.quant.strategy.loader import load_strategies

    infos = load_strategies(QUANT_STRATEGY_DIR)
    # Windows 下 info.file 可能是反斜杠路径，统一替换为正斜杠再匹配
    gold = [i for i in infos if i.file.replace("\\", "/").startswith("user_data/strategies/futures_00")]
    assert len(gold) == 4, f"应发现 4 个 futures_00N 策略，实际 {[i.file for i in gold]}"
    assert all(i.mode == "event" for i in gold), "黄金策略应为事件模式"
