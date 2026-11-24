import { describe, expect, it } from "vitest";
import {
  DEFAULT_MESSAGE_FORMAT,
  MESSAGE_FORMAT_OPTIONS,
  messageFormatLabel,
  normalizeMessageFormat,
} from "../views/module_ai/chat/components/messageFormat";

describe("AI 模型消息格式选项", () => {
  it("提供四种消息格式且默认 OpenAI Chat Completions", () => {
    expect(MESSAGE_FORMAT_OPTIONS.map((o) => o.value)).toEqual([
      "anthropic",
      "openai_chat",
      "openai_responses",
      "gemini",
    ]);
    expect(DEFAULT_MESSAGE_FORMAT).toBe("openai_chat");
  });

  it("每项都有中文标签与英文协议标注", () => {
    for (const option of MESSAGE_FORMAT_OPTIONS) {
      expect(option.label.length).toBeGreaterThan(0);
      expect(option.hint.length).toBeGreaterThan(0);
    }
    expect(messageFormatLabel("anthropic")).toContain("Anthropic");
    expect(messageFormatLabel("gemini")).toContain("Gemini");
  });

  it("未知格式归一化为默认值（兼容历史配置）", () => {
    expect(normalizeMessageFormat("bogus")).toBe("openai_chat");
    expect(normalizeMessageFormat(undefined)).toBe("openai_chat");
    expect(normalizeMessageFormat("anthropic")).toBe("anthropic");
  });
});
