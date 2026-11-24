/**
 * AI 分析研究提示词纯函数回归测试。
 *
 * 覆盖：研究模式清单、回答契约、对照标的推导、快捷提示词生成、
 * 发送消息的上下文组装（标的/市场/契约必须进入最终提问）。
 */
import { describe, it, expect } from "vitest";
import {
  buildStarterPrompts,
  comparisonSymbols,
  composeAnalysisMessage,
  researchModes,
  researchResponseContract,
} from "@views/module_market/ai-analysis/prompts.ts";

describe("researchModes", () => {
  it("包含六种研究模式且键唯一", () => {
    const modes = researchModes();
    expect(modes).toHaveLength(6);
    const keys = modes.map((m) => m.key);
    expect(new Set(keys).size).toBe(keys.length);
    expect(keys).toContain("research");
    expect(keys).toContain("technical");
    expect(keys).toContain("plan");
  });
});

describe("researchResponseContract", () => {
  it("未知模式回退到 research 契约", () => {
    expect(researchResponseContract("no-such-mode")).toBe(researchResponseContract("research"));
  });

  it("各模式契约都含结论先行的共通约束", () => {
    for (const mode of ["research", "diagnosis", "technical", "plan", "news", "macro"]) {
      expect(researchResponseContract(mode)).toContain("先给一句话结论");
    }
  });
});

describe("comparisonSymbols", () => {
  it("crypto 市场给出加密对照标的", () => {
    expect(comparisonSymbols("BTC/USDT", "crypto")).toBe("BTC/USDT、ETH/USDT、SOL/USDT");
  });

  it("未知市场只保留自身", () => {
    expect(comparisonSymbols("XYZ", "us_stock")).toContain("XYZ");
  });
});

describe("buildStarterPrompts", () => {
  it("空标的返回空列表", () => {
    expect(buildStarterPrompts("", "crypto")).toEqual([]);
  });

  it("提示词围绕当前标的且模式合法", () => {
    const prompts = buildStarterPrompts("BTC/USDT", "crypto");
    expect(prompts.length).toBeGreaterThanOrEqual(4);
    for (const item of prompts) {
      expect(item.prompt).toContain("BTC/USDT");
      expect(item.mode).toBeTruthy();
    }
  });
});

describe("composeAnalysisMessage", () => {
  it("组装后的提问包含标的、市场、问题与契约", () => {
    const message = composeAnalysisMessage({
      symbol: "BTC/USDT",
      market: "crypto",
      mode: "technical",
      question: "现在能追吗？",
    });
    expect(message).toContain("BTC/USDT");
    expect(message).toContain("crypto");
    expect(message).toContain("现在能追吗？");
    expect(message).toContain(researchResponseContract("technical"));
  });

  it("无标的时不携带标的上下文", () => {
    const message = composeAnalysisMessage({ symbol: "", market: "crypto", mode: "research", question: "宏观怎么看？" });
    expect(message).not.toContain("研究标的");
    expect(message).toContain("宏观怎么看？");
  });
});
