"""实时策略错误分类测试（M5）。

背景：`run_strategy_tick` 对任何异常都置 status=2，轮询循环见到 status!=1 即退出，
一次网络抖动就让实例永久停摆、持仓失去风控。本测试锁定"可重试 vs 致命"的判定。
"""

from __future__ import annotations

from app.modules.quant.runtime.errors import is_retryable_error


def test_network_errors_are_retryable() -> None:
    assert is_retryable_error(Exception("Read timeout"))
    assert is_retryable_error(Exception("Connection reset by peer"))
    assert is_retryable_error(Exception("network error"))


def test_rate_limit_is_retryable() -> None:
    assert is_retryable_error(Exception("429 Too Many Requests"))
    assert is_retryable_error(Exception("rate limit exceeded"))


def test_exchange_maintenance_is_retryable() -> None:
    assert is_retryable_error(Exception("Service Temporarily Unavailable"))
    assert is_retryable_error(Exception("502 Bad Gateway"))
    assert is_retryable_error(Exception("503 Service Unavailable"))


def test_chinese_markers_are_retryable() -> None:
    assert is_retryable_error(Exception("请求超时"))
    assert is_retryable_error(Exception("连接被重置"))
    assert is_retryable_error(Exception("交易所维护中"))


def test_strategy_errors_are_fatal() -> None:
    assert not is_retryable_error(Exception("策略执行失败：KeyError: 'x'"))
    assert not is_retryable_error(Exception("币安现货不支持做空"))
    assert not is_retryable_error(ValueError("数据不足"))


def test_error_type_name_is_considered() -> None:
    class ConnectTimeout(Exception):
        pass

    assert is_retryable_error(ConnectTimeout("boom"))
