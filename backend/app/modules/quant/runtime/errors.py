"""实时策略运行时的错误分类（独立模块，便于单元测试）。

背景（审计 M5）：`run_strategy_tick` 此前对任何异常都置 `status=2`，
而轮询循环见到 `status != 1` 就退出，导致一次网络抖动/限流就让实例永久停摆，
持仓随之失去风控保护。这里把"可重试 / 致命"的判定抽成纯函数。
"""

from __future__ import annotations

# 可重试错误的特征词：网络/限流/超时/交易所维护等瞬时故障。
_RETRYABLE_ERROR_MARKERS: tuple[str, ...] = (
    "timeout",
    "timed out",
    "超时",
    "connection",
    "连接",
    "429",
    "too many requests",
    "限流",
    "rate limit",
    "502",
    "503",
    "504",
    "service unavailable",
    "temporarily",
    "maintenance",
    "维护",
    "network",
    "网络",
    "read timeout",
    "remotedisconnected",
    "temporarily unavailable",
)


def is_retryable_error(exc: BaseException) -> bool:
    """判断异常是否属于可重试的瞬时故障。

    参数:
        exc: 待判断的异常。

    返回:
        bool: True 表示可重试（应保持实例运行），False 表示致命（置异常状态）。
    """
    text = f"{type(exc).__name__}: {exc}".lower()
    return any(marker in text for marker in _RETRYABLE_ERROR_MARKERS)
