/**
 * Web3 密钥页统一跳转目标（保留账户管理与 web3 两个入口的数据同步）。
 * 两个入口本就共用 quant_exchange_key(market=web3) 同一张表，收敛为单一
 * 维护页面，避免用户误以为存在两套密钥。
 */

/** 账户管理 Web3 密钥页命名路由（与菜单一致） */
export const ACCOUNT_WEB3_ROUTE = "AccountWeb3";
/** 命名路由缺失时的路径回退 */
export const ACCOUNT_WEB3_PATH = "/account/web3";

/**
 * 生成跳转目标：优先命名路由，缺失时回退路径。
 *
 * @param hasRoute 判断命名路由是否存在的函数（通常 router.hasRoute）
 */
export function resolveKeyPageTarget(hasRoute: (name: string) => boolean): { name: string } | { path: string } {
  return hasRoute(ACCOUNT_WEB3_ROUTE) ? { name: ACCOUNT_WEB3_ROUTE } : { path: ACCOUNT_WEB3_PATH };
}
