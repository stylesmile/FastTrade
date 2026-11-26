/** 模拟盘策略虚拟账本持仓聚合的纯逻辑单测（审计 U7）。 */

import { describe, expect, it } from "vitest";
import { collectPaperPositions, type PaperPositionRow } from "../views/module_quant/components/paperStrategyPositions.ts";

const rows: PaperPositionRow[] = [
  { id: 1, name: "BTC", symbol: "BTC/USDT", account: { long_qty: 0.5, short_qty: 0, long_cost: 60000, equity: 11000, realized_pnl: 100 } },
  { id: 2, name: "ETH", symbol: "ETH/USDT", account: { long_qty: 0, short_qty: 2, equity: 9000 } },
  { id: 3, name: "空仓", symbol: "X/USDT", account: { long_qty: 0, short_qty: 0, equity: 10000 } },
  { id: 4, name: "无快照", symbol: "Y/USDT", account: null },
];

describe("模拟盘策略虚拟账本持仓聚合", () => {
  it("只保留有持仓的实例", () => {
    const views = collectPaperPositions(rows);
    expect(views.map((v) => v.id)).toEqual([1, 2]);
  });

  it("归一化数值并对缺失字段兜底为 0", () => {
    const views = collectPaperPositions(rows);
    expect(views[0]!.long_qty).toBe(0.5);
    expect(views[1]!.short_qty).toBe(2);
    expect(views[1]!.long_cost).toBe(0);
  });

  it("空列表/空输入返回空数组", () => {
    expect(collectPaperPositions([])).toEqual([]);
    expect(collectPaperPositions(null)).toEqual([]);
  });
});
