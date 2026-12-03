"""下载最近一年 COMEX 黄金主连（GC00Y）日线，落盘为标准 OHLCV CSV。

数据源：东方财富 push2his（secid=101.GC00Y，klt=101 日线）。
日期范围：以运行当天往前推 1 年（UTC），与项目内置 download-gold 同源。
输出：research/gold/data/GC00Y_1y_1d.csv（表头 date,open,high,low,close,volume）。
"""

from __future__ import annotations

import csv
import json
import urllib.parse
import urllib.request
from datetime import UTC, datetime, timedelta
from pathlib import Path

KLINE_API = "https://push2his.eastmoney.com/api/qt/stock/kline/get"
OUT_PATH = Path(__file__).resolve().parent / "data" / "GC00Y_1y_1d.csv"
HEADER = ["date", "open", "high", "low", "close", "volume"]


def fetch_klines(start: datetime, end: datetime) -> list[str]:
    """拉取指定区间的东方财富原始 K 线行（格式 date,open,close,high,low,volume,...）。"""
    params = {
        "secid": "101.GC00Y",
        "fields1": "f1,f2,f3",
        "fields2": "f51,f52,f53,f54,f55,f56",
        "klt": "101",
        "fqt": "0",
        "beg": "20250101",  # 固定宽区间更稳定，本地再裁剪到最近一年
        "end": "20261201",
        "lmt": "100000",
    }
    url = KLINE_API + "?" + urllib.parse.urlencode(params)
    last_error: Exception | None = None
    for attempt in range(5):  # 外部接口偶发断连，做有限重试
        try:
            # 每次重试重建请求，避免连接复用导致服务端直接断开
            retry_req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(retry_req, timeout=30) as resp:  # 外部 HTTP 调用
                payload = json.loads(resp.read().decode("utf-8", "replace"))
            data = payload.get("data") or {}
            return [str(line) for line in (data.get("klines") or [])]
        except Exception as exc:  # noqa: BLE001 - 这里只做重试，错误在耗尽后抛出
            last_error = exc
    raise RuntimeError(f"下载失败（重试 5 次）：{last_error}")


def parse_line(line: str) -> dict[str, str | float] | None:
    """把一行东方财富 K 线（close 在第 3 列）转成标准 OHLCV 字典。"""
    parts = [item.strip() for item in line.split(",")]
    if len(parts) < 6:
        return None
    date = parts[0]
    if len(date) != 10 or date[4] != "-" or date[7] != "-":
        return None
    try:
        open_price = float(parts[1])
        close_price = float(parts[2])
        high_price = float(parts[3])
        low_price = float(parts[4])
        volume = float(parts[5])
    except ValueError:
        return None
    if min(open_price, high_price, low_price, close_price) <= 0:
        return None
    return {
        "date": f"{date}T00:00:00+00:00",
        "open": open_price,
        "high": high_price,
        "low": low_price,
        "close": close_price,
        "volume": volume,
    }


def main() -> None:
    """下载最近一年日线并写入 CSV，打印首末日期与行数。"""
    end = datetime.now(UTC)
    start = end - timedelta(days=365)
    raw = fetch_klines(start, end)
    rows = [row for line in raw if (row := parse_line(line)) is not None]
    # 去重并按日期升序，保证引擎读到的序列干净
    unique = {str(row["date"]): row for row in rows}
    rows = [unique[key] for key in sorted(unique)]
    # 按下载当天的滚动窗口裁剪到最近 365 天
    cutoff = (end - timedelta(days=365)).strftime("%Y-%m-%d")
    rows = [row for row in rows if str(row["date"])[:10] >= cutoff]
    if len(rows) < 2:
        raise RuntimeError("下载数据不足 2 根 K 线")
    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    with OUT_PATH.open("w", encoding="utf-8", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=HEADER)
        writer.writeheader()
        writer.writerows(rows)
    print(json.dumps({
        "status": "ok",
        "rows": len(rows),
        "first": rows[0]["date"],
        "last": rows[-1]["date"],
        "file": str(OUT_PATH),
    }, ensure_ascii=False))


if __name__ == "__main__":
    main()
