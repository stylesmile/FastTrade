/**
 * 模拟盘/实盘「实例详情」选中状态的会话持久化（审计 U10）。
 *
 * 纯逻辑、与组件解耦：用 sessionStorage 记住当前详情实例 ID，
 * 页面刷新后自动恢复，避免详情状态丢失。按 mode 区分 key，防止 paper/live 串台。
 */

/** 生成某个模式的存储 key */
export function detailStorageKey(mode: "paper" | "live"): string {
  return `quant-live-detail-${mode}`;
}

/** 记住当前详情实例 ID；id 为空时清除 */
export function rememberDetailId(mode: "paper" | "live", id: number | null, storage: Pick<Storage, "setItem" | "removeItem">): void {
  const key = detailStorageKey(mode);
  if (id == null) storage.removeItem(key);
  else storage.setItem(key, String(id));
}

/** 读取上次记住的详情实例 ID；无效值返回 null */
export function recallDetailId(mode: "paper" | "live", storage: Pick<Storage, "getItem">): number | null {
  const raw = storage.getItem(detailStorageKey(mode));
  if (!raw) return null;
  const id = Number(raw);
  return Number.isInteger(id) && id > 0 ? id : null;
}
