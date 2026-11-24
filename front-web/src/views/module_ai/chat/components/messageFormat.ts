/** AI 模型消息格式（协议）选项：与后端 AiModelConfigSchema.message_format 严格一致 */

export type MessageFormat = "openai_chat" | "openai_responses" | "anthropic" | "gemini";

export interface MessageFormatOption {
  value: MessageFormat;
  label: string;
  hint: string;
}

/** 下拉顺序对齐常见聚合网关控制台：原生协议在前，OpenAI 兼容在后 */
export const MESSAGE_FORMAT_OPTIONS: MessageFormatOption[] = [
  { value: "anthropic", label: "Anthropic Messages", hint: "原生 /v1/messages 协议" },
  { value: "openai_chat", label: "OpenAI Chat Completions", hint: "兼容 /chat/completions（默认）" },
  { value: "openai_responses", label: "OpenAI Responses API", hint: "兼容 /responses 协议" },
  { value: "gemini", label: "Gemini Native generateContent", hint: "原生 :generateContent 协议" },
];

export const DEFAULT_MESSAGE_FORMAT: MessageFormat = "openai_chat";

/** 未知/历史空值归一化到默认格式 */
export function normalizeMessageFormat(value: unknown): MessageFormat {
  return MESSAGE_FORMAT_OPTIONS.some((o) => o.value === value) ? (value as MessageFormat) : DEFAULT_MESSAGE_FORMAT;
}

/** 取格式的展示标签 */
export function messageFormatLabel(value: unknown): string {
  return MESSAGE_FORMAT_OPTIONS.find((o) => o.value === value)?.label ?? messageFormatLabel(DEFAULT_MESSAGE_FORMAT);
}
