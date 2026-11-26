/** 实例详情会话持久化的纯逻辑单测（审计 U10）。 */

import { describe, expect, it } from "vitest";
import { detailStorageKey, recallDetailId, rememberDetailId } from "../views/module_quant/components/detailPersistence.ts";

class MemoryStorage {
  private data = new Map<string, string>();
  getItem(key: string) { return this.data.get(key) ?? null; }
  setItem(key: string, value: string) { this.data.set(key, value); }
  removeItem(key: string) { this.data.delete(key); }
}

describe("实例详情会话持久化", () => {
  it("按 mode 区分存储 key，paper/live 不串台", () => {
    expect(detailStorageKey("paper")).not.toBe(detailStorageKey("live"));
  });

  it("记住后可读回", () => {
    const storage = new MemoryStorage();
    rememberDetailId("paper", 42, storage);
    expect(recallDetailId("paper", storage)).toBe(42);
  });

  it("传 null 时清除，读回 null", () => {
    const storage = new MemoryStorage();
    rememberDetailId("live", 7, storage);
    rememberDetailId("live", null, storage);
    expect(recallDetailId("live", storage)).toBeNull();
  });

  it("无效值读回 null", () => {
    const storage = new MemoryStorage();
    storage.setItem(detailStorageKey("paper"), "abc");
    expect(recallDetailId("paper", storage)).toBeNull();
  });
});
