"""黄金期货历史数据下载器（COMEX 黄金主连，东方财富数据源）。

目的 | Purpose:
    中金所没有黄金期货（黄金在上期所 AU，公开历史接口已失效），币安 PAXG
    最早只有 2021 年数据，均无法满足 7 年历史。COMEX 黄金主连是全球黄金期货
    基准，东方财富镜像可回溯到 2018 年，本模块把它转成项目标准 OHLCV CSV。

东方财富字段顺序 | Field order:
    ``date,open,close,high,low,volume[,amount,amplitude]``
    注意 close 是第 3 列、high 是第 4 列——与标准 OHLCV 顺序不同，必须重排。

数据源 | Data source:
    ``https://push2his.eastmoney.com/api/qt/stock/kline/get``
    secid=101.GC00Y（COMEX 黄金连续），klt=101（日线）。

无未来数据 | No look-ahead:
    只解析已完成交易日的数据；下载区间由调用方指定。
"""

from __future__ import annotations

from datetime import UTC, datetime  # 导入时间工具 | Import datetime helpers
from typing import Any  # 导入任意类型 | Import Any

import httpx  # 导入 HTTP 客户端 | Import HTTP client

from app.core.exceptions import CustomException  # 导入业务异常 | Import domain exception

# 东方财富黄金主连 secid 与展示标识符 | EastMoney COMEX gold continuous secid and symbol
GOLD_SECID = "101.GC00Y"  # COMEX 黄金连续（美元/盎司）| COMEX gold continuous (USD/oz)
GOLD_SYMBOL = "GC00Y"  # 项目内数据标识符 | Internal data symbol
KLINE_API = "https://push2his.eastmoney.com/api/qt/stock/kline/get"  # 日线接口 | Daily kline endpoint
REQUEST_TIMEOUT = 30.0  # 单次请求超时 | Request timeout
USER_AGENT = "FastTradeQuant/1.0"  # 请求标识 | Request UA

CSV_COLUMNS = ["date", "open", "high", "low", "close", "volume"]  # 标准 OHLCV 列序 | Standard column order


def parse_kline_line(line: str) -> dict[str, float | str] | None:
    """解析一行东方财富 K 线为标准 OHLCV。

    参数 | Args:
        line: 形如 ``2026-01-02,4340.0,4341.9,4414.8,4319.7,149435`` 的原始行 | Raw kline line.

    返回 | Returns:
        dict | None: 标准 OHLCV 行；非法行返回 None | Standard row or None when invalid.
    """
    parts = [part.strip() for part in str(line or "").split(",")]  # 拆分并去空白 | Split and trim
    if len(parts) < 6:  # 字段不足 | Too few columns
        return None  # 拒绝 | Reject
    date_text = parts[0]  # 日期字段 | Date field
    if len(date_text) != 10 or date_text[4] != "-" or date_text[7] != "-":  # 简单日期格式校验 | Simple YYYY-MM-DD check
        return None  # 格式非法 | Invalid format
    try:  # 数值转换 | Numeric coercion
        open_price = float(parts[1])  # 开盘 | Open
        close_price = float(parts[2])  # 收盘（第 3 列）| Close (3rd column)
        high_price = float(parts[3])  # 最高（第 4 列）| High (4th column)
        low_price = float(parts[4])  # 最低（第 5 列）| Low (5th column)
        volume = float(parts[5])  # 成交量 | Volume
    except (TypeError, ValueError):  # 非法数值 | Invalid numbers
        return None  # 拒绝 | Reject
    if min(open_price, high_price, low_price, close_price) <= 0:  # 价格必须为正 | Prices must be positive
        return None  # 拒绝 | Reject
    # 归一化日期为 ISO8601 UTC，与项目其它 CSV 口径一致 | Normalize to ISO8601 UTC
    iso_date = f"{date_text}T00:00:00+00:00"  # 日线用当日 00:00Z | Daily bar at 00:00Z
    return {
        "date": iso_date,  # 日期 | Date
        "open": open_price,  # 开 | Open
        "high": high_price,  # 高 | High
        "low": low_price,  # 低 | Low
        "close": close_price,  # 收 | Close
        "volume": volume,  # 量 | Volume
    }


def parse_payload(lines: list[str]) -> list[dict[str, float | str]]:
    """批量解析 K 线行，跳过非法行。

    参数 | Args:
        lines: 原始行列表 | Raw lines.

    返回 | Returns:
        list: 合法 OHLCV 行 | Valid OHLCV rows.
    """
    rows: list[dict[str, float | str]] = []  # 结果容器 | Result container
    for line in lines:  # 逐行解析 | Parse each line
        row = parse_kline_line(line)  # 单行解析 | Parse one
        if row is not None:  # 合法才保留 | Keep valid rows
            rows.append(row)  # 追加 | Append
    return rows  # 返回 | Return


async def download_gold_futures(
    years: int = 7,
    *,
    end: datetime | None = None,
    client: httpx.AsyncClient | None = None,
) -> list[dict[str, float | str]]:
    """下载最近 N 年 COMEX 黄金主连日线，返回标准 OHLCV 行。

    参数 | Args:
        years: 回溯年数，默认 7 | Years to look back, default 7.
        end: 结束时刻（UTC），None 取当前 | End instant (UTC), now when omitted.
        client: 可复用异步客户端 | Reusable async client.

    返回 | Returns:
        list: 按日期升序的 OHLCV 行 | Date-ascending OHLCV rows.

    异常 | Raises:
        CustomException: 接口不可用或无数据 | API unavailable or empty.
    """
    end_dt = end or datetime.now(UTC)  # 结束时刻 | End instant
    start_dt = end_dt.replace(year=end_dt.year - max(1, int(years)))  # 起始时刻 | Start instant
    params: dict[str, Any] = {
        "secid": GOLD_SECID,  # COMEX 黄金连续 | Gold continuous
        "fields1": "f1,f2,f3",  # 最小化字段 | Minimal fields
        "fields2": "f51,f52,f53,f54,f55,f56",  # date,open,close,high,low,volume
        "klt": "101",  # 日线 | Daily
        "fqt": "0",  # 不复权 | No adjustment
        "beg": start_dt.strftime("%Y%m%d"),  # 起始日期 | Start date
        "end": end_dt.strftime("%Y%m%d"),  # 结束日期 | End date
        "lmt": "100000",  # 一次取全 | Fetch all at once
    }
    owns_client = client is None  # 是否自建客户端 | Owned client flag
    target = client or httpx.AsyncClient(timeout=REQUEST_TIMEOUT, headers={"User-Agent": USER_AGENT})
    try:  # 保证关闭 | Ensure close
        response = await target.get(KLINE_API, params=params)  # 请求 | Request
        response.raise_for_status()  # HTTP 错误 | HTTP errors
        payload = response.json()  # 解析 JSON | Parse JSON
    except (httpx.HTTPError, ValueError) as exc:  # 网络/格式异常 | Network/format errors
        raise CustomException(msg=f"黄金期货数据下载失败：{type(exc).__name__}: {exc}") from exc
    finally:  # 关闭自建客户端 | Close owned client
        if owns_client:  # 自建 | Owned
            await target.aclose()  # 关闭 | Close
    data = payload.get("data") if isinstance(payload, dict) else None  # 取 data 段 | Extract data
    klines = (data or {}).get("klines") or []  # K 线行 | Kline rows
    if not klines:  # 无数据 | Empty
        raise CustomException(msg="黄金期货数据源未返回数据，请检查网络或数据源可用性")  # 报错 | Raise
    rows = parse_payload([str(line) for line in klines])  # 解析 | Parse
    rows.sort(key=lambda row: str(row["date"]))  # 日期升序 | Date ascending
    # 去重（同一天只保留最后一条）| De-duplicate by date, keeping the last
    unique: dict[str, dict[str, float | str]] = {}  # 去重容器 | Dedup container
    for row in rows:  # 遍历 | Iterate
        unique[str(row["date"])] = row  # 覆盖写入 | Overwrite
    return [unique[key] for key in sorted(unique)]  # 返回有序唯一行 | Return sorted unique rows
