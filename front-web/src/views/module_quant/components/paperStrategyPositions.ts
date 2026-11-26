/**
 * 模拟盘「策略虚拟账本持仓」聚合纯逻辑（审计 U7）。
 *
 * 与 UI 解耦：从模拟盘实例列表中筛选出真正有持仓的实例，供页面展示策略虚拟账本的
 * 多头/空头与净值。这样用户无需另配 demo 密钥即可看到策略自身账本的持仓。
 */

/** 策略实例行的最小结构（只取本 helper 需要的字段） */
export interface PaperPositionRow {
  id: number;
  name: string;
  symbol: string;
  account: {
    long_qty?: number | null;
    short_qty?: number | null;
    long_cost?: number | null;
    equity?: number | null;
    realized_pnl?: number | null;
  } | null;
}

/** 持仓视图行 */
export interface PaperPositionView {
  id: number;
  name: string;
  symbol: string;
  long_qty: number;
  short_qty: number;
  long_cost: number;
  equity: number;
  realized_pnl: number;
}

const _num = (value: unknown): number => (Number.isFinite(Number(value)) ? Number(value) : 0);

/**
 * 从实例列表筛选出有持仓（多头或空头不为 0）的行，并归一化为视图结构。
 *
 * @param rows 模拟盘实例列表
 */
export function collectPaperPositions(rows: PaperPositionRow[] | null | undefined): PaperPositionView[] {
  const source = Array.isArray(rows) ? rows : [];
  const views: PaperPositionView[] = [];
  for (const row of source) {
    const account = row.account ?? {};
    const long_qty = _num(account.long_qty);
    const short_qty = _num(account.short_qty);
    if (long_qty === 0 && short_qty === 0) continue; // 空仓实例不展示
    views.push({
      id: row.id,
      name: row.name ?? "",
      symbol: row.symbol ?? "",
      long_qty,
      short_qty,
      long_cost: _num(account.long_cost),
      equity: _num(account.equity),
      realized_pnl: _num(account.realized_pnl),
    });
  }
  return views;
}
