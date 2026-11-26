/** 量化模拟盘 i18n key 对齐测试（审计 U13）：中英文 quantLive 命名空间 key 必须完全一致。 */

import { describe, expect, it } from "vitest";
import zh from "../locales/langs/zh.json";
import en from "../locales/langs/en.json";

/** 取 quantLive 命名空间（经 unknown 中转以满足严格类型检查） */
const quantLiveOf = (locale: unknown): Record<string, string> =>
  (locale as { quantLive?: Record<string, string> }).quantLive ?? {};

describe("模拟盘 i18n key 对齐", () => {
  it("zh/en 都存在 quantLive 命名空间", () => {
    expect(Object.keys(quantLiveOf(zh)).length).toBeGreaterThan(0);
    expect(Object.keys(quantLiveOf(en)).length).toBeGreaterThan(0);
  });

  it("中英文 quantLive 的 key 集合完全一致", () => {
    const zhKeys = Object.keys(quantLiveOf(zh)).sort();
    const enKeys = Object.keys(quantLiveOf(en)).sort();
    expect(zhKeys).toEqual(enKeys);
  });

  it("关键文案 key 都存在", () => {
    const keys = quantLiveOf(zh);
    expect(keys).toHaveProperty("riskTitle");
    expect(keys).toHaveProperty("riskDesc");
    expect(keys).toHaveProperty("btnStart");
    expect(keys).toHaveProperty("trades");
  });
});
