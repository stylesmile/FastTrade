/**
 * 持仓快照页密钥下拉的环境过滤纯逻辑。
 *
 * paper 页只列 paper 密钥、live 页只列 live 密钥，避免用户选错环境
 * 被后端 env 校验拒绝后误以为「加了 key 不生效」。
 */

export interface KeyLike {
  env?: string;
  status?: number;
  has_api_key?: boolean;
  has_api_secret?: boolean;
}

/**
 * 过滤出当前环境可用、已填全、启用的密钥。
 *
 * @param keys 密钥列表
 * @param env 当前环境 paper/live
 */
export function filterKeysForEnv<T extends KeyLike>(keys: T[] | null | undefined, env: "paper" | "live"): T[] {
  return (Array.isArray(keys) ? keys : []).filter(
    (k) => k.env === env && k.status === 1 && k.has_api_key && k.has_api_secret,
  );
}
