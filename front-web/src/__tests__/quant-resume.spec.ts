/**
 * 量化数据下载断点续传：水位文本格式化纯函数（TDD Red → Green）。
 *
 * 水位来自 GET /api/v1/quant/data/watermark，展示为「已下载至 X（N 根）」，
 * 下载期间进度条据此反映已下载根数的增长。
 */
import { describe, expect, it } from "vitest";
import { formatWatermarkText } from "@utils/quantResume.ts";

describe("断点续传水位文本", () => {
  it("有水位时展示日期与已下载根数", () => {
    expect(
      formatWatermarkText({
        symbol: "BTC/USDT",
        interval: "1h",
        watermark_date: "2026-12-01 00:00:00",
        row_count: 12345,
      }),
    ).toBe("已下载至 2026-12-01 00:00:00（12345 根）");
  });

  it("水位存在但行数为 0 时仍展示 0 根", () => {
    expect(
      formatWatermarkText({
        symbol: "BTC/USDT",
        interval: "1h",
        watermark_date: "2026-12-01 00:00:00",
        row_count: 0,
      }),
    ).toBe("已下载至 2026-12-01 00:00:00（0 根）");
  });

  it("没有水位时给出空态文案，不抛错", () => {
    expect(formatWatermarkText(null)).toBe("暂无下载记录");
    expect(formatWatermarkText(undefined)).toBe("暂无下载记录");
  });
});
