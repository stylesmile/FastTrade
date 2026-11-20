"""Prometheus 指标暴露端点。"""

from fastapi import APIRouter, Response

from .collector import render

MetricsRouter = APIRouter(tags=["监控指标"])


@MetricsRouter.get(
    "/metrics",
    summary="Prometheus 指标",
    response_class=Response,
    include_in_schema=False,
)
async def metrics_endpoint() -> Response:
    """以 Prometheus 文本格式返回进程内 HTTP 指标（无需鉴权，供抓取器拉取）。"""
    return Response(content=render(), media_type="text/plain; version=0.0.4; charset=utf-8")
