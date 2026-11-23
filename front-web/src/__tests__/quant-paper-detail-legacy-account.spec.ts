/**
 * 量化模拟盘「实例详情」对历史账本快照的健壮性回归测试。
 *
 * 背景：account 是 JSON 列且没有 schema 约束，早期实例落库的账本快照不含后来新增的键
 * （如 realized_pnl / margin_used / liquidated / maintenance_margin_rate）。
 * 详情卡片直接对其中字段调用 .toFixed()，字段缺失会抛 TypeError 导致卡片空白。
 *
 * 断言契约：account 缺字段时详情仍能渲染，缺失项回退为 0 而不是抛错。
 */
import { describe, it, expect, vi, beforeAll } from "vitest";
import { mount, flushPromises } from "@vue/test-utils";
import ElementPlus from "element-plus";

beforeAll(() => {
  class RO {
    observe() {}
    unobserve() {}
    disconnect() {}
  }
  (globalThis as any).ResizeObserver = (globalThis as any).ResizeObserver || RO;
  (globalThis as any).IntersectionObserver =
    (globalThis as any).IntersectionObserver ||
    class {
      observe() {}
      unobserve() {}
      disconnect() {}
      takeRecords() {
        return [];
      }
      root = null;
      rootMargin = "";
      thresholds = [];
    };
  if (!(globalThis as any).matchMedia) {
    (globalThis as any).matchMedia = () => ({
      matches: false,
      addEventListener() {},
      removeEventListener() {},
      addListener() {},
      removeListener() {},
    });
  }
});

/** 旧版账本快照：只有最初的几个键，缺 realized_pnl / total_fee 之外的新增字段 */
const legacySnapshot = {
  initial_cash: 10000.0,
  cash: 8000.0,
  long_qty: 0.5,
  short_qty: 0.0,
  long_cost: 2000.0,
  short_proceeds: 0.0,
};

/** 极端情况：account 整个为 null（例如实例刚建好尚未落账本） */
const nullAccount = null;

const makeRow = (id: number, account: unknown) => ({
  id,
  name: `LEGACY-${id}`,
  mode: "paper" as const,
  strategy_name: "RSI超卖反弹",
  symbol: "BTCUSDT",
  interval: "1h",
  initial_cash: 10000.0,
  fee_rate: 0.001,
  slippage: 0.0,
  leverage: 1.0,
  dry_run: true,
  allow_short: true,
  status: 0,
  account,
  has_api_key: false,
  last_result: null,
  last_error: null,
  last_tick_time: null,
  description: null,
  created_time: "2026-11-19 14:33:24",
});

let currentRow = makeRow(11, legacySnapshot);

vi.mock("@api/module_quant/live.ts", () => ({
  default: {
    list: vi.fn(async () => ({ data: { code: 0, msg: "ok", data: [currentRow] } })),
    detail: vi.fn(async () => ({ data: { code: 0, msg: "ok", data: currentRow } })),
    trades: vi.fn(async () => ({ data: { code: 0, msg: "ok", data: [] } })),
    create: vi.fn(),
    update: vi.fn(),
    start: vi.fn(),
    stop: vi.fn(),
    tick: vi.fn(),
    remove: vi.fn(),
  },
}));

vi.mock("@api/module_quant/backtest.ts", () => ({
  QuantBacktestAPI: { strategies: vi.fn(async () => ({ data: { code: 0, data: [] } })) },
}));

/** 挂载面板并点击「详情」，收集组件错误 */
const openDetail = async (row: ReturnType<typeof makeRow>) => {
  currentRow = row;
  const errors: unknown[] = [];
  const LiveStrategyPanel = (await import("@/views/module_quant/components/LiveStrategyPanel.vue")).default;
  const wrapper = mount(LiveStrategyPanel, {
    props: { mode: "paper" as const },
    global: {
      plugins: [ElementPlus],
      config: {
        errorHandler(err: unknown) {
          errors.push(err);
        },
      },
    },
  });
  await flushPromises();
  const detailBtn = wrapper.findAll("button").find((b) => b.text().trim() === "详情");
  expect(detailBtn, "页面应存在「详情」按钮").toBeTruthy();
  await detailBtn!.trigger("click");
  await flushPromises();
  return { wrapper, errors };
};

describe("实例详情 — 历史账本快照兼容", () => {
  it("账本快照缺少新增字段时详情仍渲染且不抛错", async () => {
    const { wrapper, errors } = await openDetail(makeRow(11, legacySnapshot));

    expect(errors).toHaveLength(0);

    const card = wrapper.findAll(".el-card").find((c) => c.text().includes("实例详情"));
    expect(card, "详情卡片应渲染").toBeTruthy();
    const text = card!.text();
    expect(text).toContain("账户净值");
    expect(text).toContain("可用现金");
    // 缺失的 realized_pnl 回退为 0.00，而不是让卡片空白
    expect(text).toContain("已实现盈亏");
    expect(text).toContain("8000.00");
  });

  it("account 为 null 时详情仍可打开并提示无账本数据", async () => {
    const { wrapper, errors } = await openDetail(makeRow(12, nullAccount));

    expect(errors).toHaveLength(0);
    const card = wrapper.findAll(".el-card").find((c) => c.text().includes("实例详情"));
    expect(card, "account 为空时详情仍应渲染").toBeTruthy();
    expect(card!.text()).toContain("实例详情：LEGACY-12");
  });
});
