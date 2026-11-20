"""Prometheus 文本格式指标采集（零第三方依赖）。

提供进程级 HTTP 请求计数与耗时直方图，供 ``GET /metrics`` 暴露。
采用 Prometheus text exposition format 0.0.4 子集（counter + histogram 摘要）。
指标在进程内累积，重启清零；多 worker 部署时每个进程各暴露自己的数据。
"""

from __future__ import annotations

import threading
from collections import defaultdict
from typing import Final

# 耗时桶边界（秒）：覆盖常见 HTTP 延迟区间
_LATENCY_BUCKETS: Final[tuple[float, ...]] = (0.01, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0, 10.0)

_lock = threading.Lock()
_requests: dict[tuple[str, str, int], int] = defaultdict(int)
_latency_sum: dict[tuple[str, str], float] = defaultdict(float)
_latency_count: dict[tuple[str, str], int] = defaultdict(int)
_latency_buckets: dict[tuple[str, str, float], int] = defaultdict(int)


def _label(method: str, path: str, status: int) -> str:
    """生成 Prometheus 标签串；路径中的引号与反斜杠做转义。"""
    safe_path = path.replace("\\", "\\\\").replace('"', '\\"')
    return f'method="{method}",path="{safe_path}",status="{status}"'


def _route_label(method: str, path: str) -> str:
    """生成仅含 method/path 的标签串（直方图样本用）。"""
    safe_path = path.replace("\\", "\\\\").replace('"', '\\"')
    return f'method="{method}",path="{safe_path}"'


def observe_request(method: str, path: str, status: int, duration_seconds: float) -> None:
    """记录一次 HTTP 请求的计数与耗时。

    参数:
        method: HTTP 方法（GET/POST/...）。
        path: 请求路径（中间件传入的是路由模板或原始路径，见调用方）。
        status: 响应状态码。
        duration_seconds: 处理耗时（秒）。
    """
    with _lock:
        _requests[(method, path, status)] += 1
        route_key = (method, path)
        _latency_sum[route_key] += duration_seconds
        _latency_count[route_key] += 1
        for bucket in _LATENCY_BUCKETS:
            if duration_seconds <= bucket:
                _latency_buckets[(method, path, bucket)] += 1


def reset_metrics() -> None:
    """清空所有指标（仅供测试使用）。"""
    with _lock:
        _requests.clear()
        _latency_sum.clear()
        _latency_count.clear()
        _latency_buckets.clear()


def render() -> str:
    """渲染为 Prometheus 文本格式。"""
    lines: list[str] = [
        "# HELP fasttrade_http_requests_total HTTP 请求总数。",
        "# TYPE fasttrade_http_requests_total counter",
    ]
    with _lock:
        for (method, path, status), count in sorted(_requests.items()):
            lines.append(f"fasttrade_http_requests_total{{{_label(method, path, status)}}} {count}")

        lines.extend(
            [
                "# HELP fasttrade_http_request_duration_seconds HTTP 请求耗时直方图（秒）。",
                "# TYPE fasttrade_http_request_duration_seconds histogram",
            ]
        )
        for (method, path), total in sorted(_latency_sum.items()):
            base = _route_label(method, path)
            for bucket in _LATENCY_BUCKETS:
                count = _latency_buckets.get((method, path, bucket), 0)
                lines.append(f'fasttrade_http_request_duration_seconds_bucket{{{base},le="{bucket}"}} {count}')
            lines.append(f'fasttrade_http_request_duration_seconds_bucket{{{base},le="+Inf"}} {_latency_count[(method, path)]}')
            lines.append(f"fasttrade_http_request_duration_seconds_sum{{{base}}} {total:.6f}")
            lines.append(f"fasttrade_http_request_duration_seconds_count{{{base}}} {_latency_count[(method, path)]}")

    return "\n".join(lines) + "\n"
