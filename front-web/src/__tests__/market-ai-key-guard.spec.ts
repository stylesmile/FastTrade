import { describe, expect, it, vi } from "vitest";
import {
  buildKeyMissingMessage,
  hasConfiguredKey,
  resolveKeyGuardAction,
} from "../views/module_market/ai-analysis/keyGuard";

describe("行情 AI 分析：密钥守卫", () => {
  it("无配置项时判定为未配置密钥", () => {
    expect(hasConfiguredKey({ items: [], active_id: null })).toBe(false);
  });

  it("有配置项但 api_key 为空时判定为未配置", () => {
    expect(
      hasConfiguredKey({
        items: [{ id: "1", name: "空密钥", base_url: "https://api.openai.com/v1", api_key: "", model_id: "gpt-4", temperature: 0.7, created_time: null }],
        active_id: "1",
      })
    ).toBe(false);
  });

  it("存在带 api_key 的配置项时判定为已配置", () => {
    expect(
      hasConfiguredKey({
        items: [{ id: "1", name: "有效", base_url: "https://api.openai.com/v1", api_key: "sk-xxx", model_id: "gpt-4", temperature: 0.7, created_time: null }],
        active_id: null,
      })
    ).toBe(true);
  });

  it("提示文案包含跳转说明", () => {
    const msg = buildKeyMissingMessage();
    expect(msg).toContain("AI API 密钥");
    expect(msg).toContain("去配置");
  });

  it("用户选择去配置时返回跳转动作", async () => {
    const confirm = vi.fn().mockResolvedValue("confirm");
    const action = await resolveKeyGuardAction(false, confirm);
    expect(action).toBe("navigate");
    expect(confirm).toHaveBeenCalledTimes(1);
  });

  it("已有密钥时不弹窗、不跳转", async () => {
    const confirm = vi.fn();
    const action = await resolveKeyGuardAction(true, confirm);
    expect(action).toBe("stay");
    expect(confirm).not.toHaveBeenCalled();
  });

  it("用户取消弹窗时留在当前页", async () => {
    const confirm = vi.fn().mockRejectedValue(new Error("cancel"));
    const action = await resolveKeyGuardAction(false, confirm);
    expect(action).toBe("stay");
  });
});
