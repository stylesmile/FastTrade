/**
 * 行情 AI 分析页的密钥守卫纯逻辑。
 *
 * 与 UI 解耦：只负责判定是否已配置密钥、生成提示文案、把用户选择映射为动作，
 * 便于 Vitest 直接覆盖；弹窗（ElMessageBox）与路由跳转由页面层执行。
 */

import type { AiModelConfigList } from "@api/module_ai/chat.ts";

/** 询问文案：明确告知未配置密钥及「去配置」选项 */
export function buildKeyMissingMessage(): string {
  return "尚未配置 AI API 密钥，无法进行分析。是否前往「AI API 密钥管理」页面去配置？";
}

/** 是否已配置至少一个可用的密钥（api_key 非空） */
export function hasConfiguredKey(config: AiModelConfigList | null | undefined): boolean {
  const items = config?.items ?? [];
  return items.some((item) => !!item?.api_key?.trim());
}

/**
 * 根据「是否已配置」与用户的确认结果，决定是否跳转密钥管理页。
 *
 * @param hasKey 是否已配置密钥
 * @param confirm 询问函数（返回 Promise，resolve 代表去配置，reject/取消代表留下）
 * @returns "navigate" 跳转配置页；"stay" 留在当前页
 */
export async function resolveKeyGuardAction(
  hasKey: boolean,
  confirm: () => Promise<unknown>
): Promise<"navigate" | "stay"> {
  if (hasKey) return "stay";
  try {
    await confirm();
    return "navigate";
  } catch {
    return "stay";
  }
}
