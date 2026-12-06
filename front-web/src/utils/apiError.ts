/**
 * 从请求异常中提取可展示的后端错误消息。
 *
 * 项目的 request 封装可能 reject 响应信封（msg 在 e.data.msg / e.response.data.msg）
 * 或普通 Error（文案在 e.message），统一在此收敛，避免页面静默吞掉失败。
 */

export interface ApiErrorLike {
  data?: { msg?: string } | null;
  response?: { data?: { msg?: string } | null } | null;
  msg?: string;
  message?: string;
}

/** 提取错误消息；无可用文案时返回 fallback。 */
export function extractApiErrorMessage(err: unknown, fallback: string): string {
  const e = (err ?? {}) as ApiErrorLike;
  return e.data?.msg || e.response?.data?.msg || e.msg || e.message || fallback;
}
