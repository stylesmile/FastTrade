/**
 * 模拟盘/实盘持仓的「未配置密钥 → 去配置」守卫纯逻辑。
 *
 * 与 UI 解耦：只负责判定错误是否为“未配置交易所密钥”、生成跳转目标，
 * 便于 Vitest 直接覆盖；弹窗/按钮渲染与路由跳转由组件层执行。
 */

/** 后端“尚未配置交易所密钥”的关键短语 */
const MISSING_KEY_PHRASES = ["尚未配置交易所密钥", "请先在密钥管理中添加 API Key/Secret"] as const;

/** 所有候选路由都不存在时兜底跳转的账户管理路径 */
export const KEY_CONFIG_FALLBACK_PATH = "/account/web3";

/**
 * 判断一条错误文案是否表示“尚未配置交易所密钥”。
 *
 * @param message 错误文案（可能来自 e.data.msg / e.message）
 */
export function isMissingExchangeKeyError(message: string | null | undefined): boolean {
  if (!message) return false;
  return MISSING_KEY_PHRASES.some((phrase) => message.includes(phrase));
}

/**
 * 密钥配置页跳转目标：按优先级选择当前存在的路由。
 *
 * 兼容两套菜单（历史 QuantKey 与新版账户管理），均为 market=web3 的币安密钥配置页；
 * 全部缺失时回退到路径，保证按钮始终可跳转。
 *
 * @param hasRoute 判定路由名是否存在的函数（通常由 router.hasRoute 提供）
 */
export function resolveKeyConfigTarget(hasRoute: (name: string) => boolean): { name: string } | { path: string } {
  // 量化模块内的密钥页（旧菜单）优先，与持仓页同一菜单树、权限一致
  if (hasRoute("QuantKey")) return { name: "QuantKey" };
  // 新版账户管理的 web3 / 币安页同为 binance 柜台密钥配置入口
  if (hasRoute("AccountWeb3")) return { name: "AccountWeb3" };
  if (hasRoute("AccountBinance")) return { name: "AccountBinance" };
  return { path: KEY_CONFIG_FALLBACK_PATH };
}
