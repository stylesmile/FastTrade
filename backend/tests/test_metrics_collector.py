"""Prometheus 指标采集单元测试（不依赖 conftest）。"""

from __future__ import annotations

from app.modules.monitor.metrics.collector import observe_request, render, reset_metrics


def setup_method() -> None:
    reset_metrics()


def test_render_includes_help_and_type_headers() -> None:
    text = render()
    assert "# HELP fasttrade_http_requests_total" in text
    assert "# TYPE fasttrade_http_requests_total counter" in text
    assert "# TYPE fasttrade_http_request_duration_seconds histogram" in text


def test_observe_records_request_counter() -> None:
    observe_request("GET", "/api/v1/system/user/page", 200, 0.01)
    text = render()
    assert 'fasttrade_http_requests_total{method="GET",path="/api/v1/system/user/page",status="200"} 1' in text


def test_observe_aggregates_same_route() -> None:
    observe_request("GET", "/api/v1/a", 200, 0.01)
    observe_request("GET", "/api/v1/a", 200, 0.02)
    text = render()
    assert 'fasttrade_http_requests_total{method="GET",path="/api/v1/a",status="200"} 2' in text


def test_histogram_counts_buckets_and_inf() -> None:
    observe_request("GET", "/api/v1/b", 200, 0.05)
    text = render()
    assert 'fasttrade_http_request_duration_seconds_bucket{method="GET",path="/api/v1/b",le="0.05"} 1' in text
    assert 'fasttrade_http_request_duration_seconds_bucket{method="GET",path="/api/v1/b",le="+Inf"} 1' in text
    assert 'fasttrade_http_request_duration_seconds_count{method="GET",path="/api/v1/b"} 1' in text
    assert "fasttrade_http_request_duration_seconds_sum" in text


def test_escapes_quotes_in_path() -> None:
    observe_request("GET", '/api/v1/a"b', 200, 0.01)
    text = render()
    assert 'path="/api/v1/a\\"b"' in text


def test_status_is_label_dimension() -> None:
    observe_request("GET", "/api/v1/c", 200, 0.01)
    observe_request("GET", "/api/v1/c", 500, 0.01)
    text = render()
    assert 'status="200"} 1' in text
    assert 'status="500"} 1' in text
