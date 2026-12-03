"""检查一年黄金日线的数据特征，为策略设计提供依据。"""

from __future__ import annotations

import pandas as pd


def main() -> None:
    """打印月度收益、波动率、最大回撤等统计。"""
    df = pd.read_csv("research/gold/data/GC00Y_1y_1d.csv", parse_dates=["date"])
    df = df.sort_values("date").set_index("date")
    ret = df["close"].pct_change().dropna()
    print("rows", len(df), "range", df.index[0].date(), df.index[-1].date())
    print("close first/last", df["close"].iloc[0], df["close"].iloc[-1], "total", df["close"].iloc[-1] / df["close"].iloc[0] - 1)
    print("daily vol", ret.std(), "annual vol", ret.std() * (252**0.5))
    print("best/worst day", ret.max(), ret.min())
    eq = (1 + ret).cumprod()
    mdd = (eq / eq.cummax() - 1).min()
    print("buyhold mdd", mdd)
    monthly = df["close"].resample("ME").last().pct_change().dropna()
    print("monthly returns:")
    print(monthly.round(4).to_string())
    # 滚动 20 日均线趋势强度
    ma20 = df["close"].rolling(20).mean()
    above = (df["close"] > ma20).mean()
    print("fraction above ma20", above)


if __name__ == "__main__":
    main()
