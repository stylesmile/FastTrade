"""数据质量检查：OHLC 逻辑、缺口、重复时间戳、零成交（对齐 vnpy data_manager）。

纯函数模块，不依赖数据库与网络。回测前调用，输出可审计的质量报告，
让脏数据（虚假信号、失真绩效的根源）对用户可见。
"""

from __future__ import annotations

from typing import Any

from ..strategy.trading_base import interval_to_seconds, parse_bar_time


def _attr_getter(obj: Any):
    """返回绑定到 obj 的属性读取函数，避免闭包捕获循环变量。"""
    return lambda key, default=None: getattr(obj, key, default)


def check_data_quality(candles: list[Any], *, interval: str = "1d") -> dict[str, Any]:
    """检查 K 线序列质量，返回汇总报告。

    检查项：
    - OHLC 逻辑：high >= max(open, close)、low <= min(open, close)、价格为正
    - 重复时间戳
    - 时间缺口（按 interval 计算期望间隔）
    - 零成交量

    参数 | Parameters:
        candles: K 线序列（含 date/open/high/low/close/volume）| Candle series.
        interval: K 线周期，用于缺口检测 | Candle interval for gap detection.

    返回 | Returns:
        dict: 含 total_bars/ohlc_violations/duplicate_timestamps/time_gaps/
            zero_volume_bars/issue_count 的报告 | Quality report dict.
    """
    total = len(candles)  # 总根数 | Total bars
    ohlc_bad = 0  # OHLC 逻辑违规 | OHLC violations
    zero_volume = 0  # 零成交 | Zero volume
    seen: set[str] = set()  # 已见时间戳 | Seen timestamps
    duplicates = 0  # 重复数 | Duplicate count
    times_ms: list[int] = []  # 解析后的开盘毫秒（升序）| Parsed open times (ascending)

    for c in candles:  # 逐根检查 | Check each bar
        # 同时兼容 Candle 对象（回测）与 OHLCV 字典（下载/导入），便于链路各阶段复用
        if isinstance(c, dict):  # 字典形态 | Dict form
            get = c.get  # type: ignore[assignment]
        else:  # Candle 对象 | Candle object
            get = _attr_getter(c)  # 绑定当前对象，避免闭包捕获循环变量 | Bind current object
        try:  # 数值转换容错 | Tolerate conversion errors
            o = float(get("open"))
            h = float(get("high"))
            low_px = float(get("low"))
            cl = float(get("close"))
            v = float(get("volume"))
        except (TypeError, ValueError):  # 非法数值 | Invalid numeric
            ohlc_bad += 1  # 计为逻辑违规 | Count as violation
            continue  # 跳过 | Skip
        if (  # OHLC 逻辑校验 | OHLC logic checks
            o <= 0 or h <= 0 or low_px <= 0 or cl <= 0  # 价格为正 | Positive prices
            or h < max(o, cl) or low_px > min(o, cl) or h < low_px  # 高低价关系 | High/low relationships
        ):
            ohlc_bad += 1  # 记录违规 | Record violation
        if v <= 0:  # 零成交 | Zero volume
            zero_volume += 1  # 记录 | Record
        date_text = str(get("date"))  # 时间戳 | Timestamp
        if date_text in seen:  # 重复时间戳 | Duplicate timestamp
            duplicates += 1  # 记录 | Record
        seen.add(date_text)  # 登记 | Register
        parsed = parse_bar_time(date_text)  # 解析时间 | Parse time
        if parsed is not None:  # 有效时间 | Valid time
            times_ms.append(int(parsed.timestamp() * 1000))  # 转毫秒 | To ms

    # 时间缺口：按周期计算期望间隔，统计相邻根之间的缺失数量 | Time gaps by interval
    gaps = 0  # 缺口总数 | Total gaps
    step = max(1, int(interval_to_seconds(interval))) * 1000  # 期望间隔毫秒 | Expected step ms
    ordered = sorted(times_ms)  # 升序 | Ascending
    for i in range(1, len(ordered)):  # 逐对比较 | Compare pairs
        diff = ordered[i] - ordered[i - 1]  # 实际间隔 | Actual diff
        if diff > step:  # 超过期望间隔 | Gap detected
            gaps += max(0, diff // step - 1)  # 缺失根数 | Missing bars

    issue_count = ohlc_bad + duplicates + gaps + zero_volume  # 问题总数 | Total issues
    return {  # 返回报告 | Return report
        "total_bars": total,  # 总根数 | Total bars
        "ohlc_violations": ohlc_bad,  # OHLC 违规数 | OHLC violations
        "duplicate_timestamps": duplicates,  # 重复时间戳数 | Duplicate timestamps
        "time_gaps": gaps,  # 时间缺口数 | Time gaps
        "zero_volume_bars": zero_volume,  # 零成交根数 | Zero-volume bars
        "issue_count": issue_count,  # 问题总数 | Total issues
        "clean": issue_count == 0,  # 是否干净 | Whether clean
    }  # 报告结束 | End of report
