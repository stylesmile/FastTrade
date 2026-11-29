"""A股行情下载：东方财富公开 K 线接口，产出标准 OHLCV。

纯函数 + 异步下载入口，供 CLI `quant download-astock` 调用。
东方财富字段顺序：date,open,close,high,low,volume,amount,amplitude,...
注意 close(收盘)在 high/low 之前，解析时不能按常规 OHLC 顺序处理。
"""

from __future__ import annotations

from typing import Any

import httpx

# 东方财富历史 K 线接口（无需密钥，公开只读）
EASTMONEY_KLINE_URL = "https://push2his.eastmoney.com/api/qt/stock/kline/get"

# 周期 → 东方财富 klt（分钟数；日/周/月为特殊值）
_KLT = {
    "1m": 1, "5m": 5, "15m": 15, "30m": 30,
    "1h": 60, "2h": 120, "4h": 240,
    "1d": 101, "1w": 102, "1M": 103,
}


def interval_to_klt(interval: str) -> int:
    """把标准周期映射为东方财富 klt。"""
    try:
        return _KLT[interval]
    except KeyError as exc:
        raise ValueError(f"不支持的 A股 K 线周期 {interval}，可选：{sorted(_KLT)}") from exc


def to_secid(symbol: str) -> str:
    """把 `600519.SH` 转为东方财富 secid（沪市 1.、深市 0.）。"""
    code, _, suffix = symbol.strip().partition(".")
    if not (code.isdigit() and len(code) == 6):
        raise ValueError(f"A股代码格式无效：{symbol}，示例 600519.SH")
    market = suffix.upper()
    if market in {"SH", "SS", "XSHG"}:  # 上海（含同花顺别名）| Shanghai
        prefix = "1"
    elif market in {"SZ", "XSHE"}:  # 深圳 | Shenzhen
        prefix = "0"
    else:
        raise ValueError(f"未知 A股市场后缀：{suffix}，应为 SH/SZ")
    return f"{prefix}.{code}"


def parse_kline_response(payload: dict[str, Any]) -> list[dict[str, Any]]:
    """把东方财富响应解析为标准 OHLCV 行。

    东方财富 klines 单行为 `date,open,close,high,low,volume,...`，
    volume 单位为手，这里保持原值（与 CSV 体积字段口径一致）。
    """
    data = (payload or {}).get("data") or {}
    lines = data.get("klines") or []
    rows: list[dict[str, Any]] = []
    for line in lines:  # 逐行解析 | Parse each line
        parts = str(line).split(",")
        if len(parts) < 6:  # 字段不足 | Malformed line
            continue
        try:  # 数值转换 | Numeric conversion
            rows.append({
                "date": parts[0],
                "open": float(parts[1]),
                "close": float(parts[2]),  # 东方财富 f53=收盘 | close is 3rd
                "high": float(parts[3]),
                "low": float(parts[4]),
                "volume": float(parts[5]),
            })
        except (TypeError, ValueError):  # 非法数值跳过 | Skip invalid
            continue
    return rows


async def fetch_astock_klines(
    symbol: str,
    interval: str,
    *,
    start: str = "19900101",
    end: str = "20500101",
    client: httpx.AsyncClient | None = None,
) -> list[dict[str, Any]]:
    """从东方财富拉取 A股 K 线（异步，公开只读，无需密钥）。"""
    secid = to_secid(symbol)  # 校验代码并转 secid | Validate and convert
    klt = interval_to_klt(interval)  # 周期映射 | Interval mapping
    params = {
        "secid": secid,
        "fields1": "f1,f2,f3,f4,f5,f6",
        "fields2": "f51,f52,f53,f54,f55,f56,f57,f58",
        "klt": klt,
        "fqt": 1,  # 前复权 | Forward-adjusted
        "beg": start,
        "end": end,
    }
    owns_client = client is None  # 是否自行管理客户端 | Whether to close the client
    client = client or httpx.AsyncClient(timeout=30.0)  # 新建或复用 | Create or reuse
    try:  # 请求并解析 | Request and parse
        response = await client.get(EASTMONEY_KLINE_URL, params=params)
        response.raise_for_status()  # 非 2xx 抛异常 | Raise on HTTP error
        return parse_kline_response(response.json())  # 解析为标准行 | Parse to standard rows
    finally:  # 仅关闭自行创建的客户端 | Close only self-owned client
        if owns_client:
            await client.aclose()
