/**
 * 量化模拟盘实例列表：创建时间列回归测试。
 *
 * 需求：模拟盘（web3 paper）实例列表需要展示「创建时间」，便于核对实例是何时建的。
 * 断言行为与契约：
 *   1. 列表存在「创建时间」列，展示后端返回的 created_time；
 *   2. created_time 缺失时回退为「-」，不出现 Invalid Date；
 *   3. 详情卡片也展示该实例的创建时间。
 */
import { describe, it, expect, vi, beforeAll } from "vitest";
import { mount, flushPromises } from "@vue/test-utils";
import ElementPlus from "element-plus";

// jsdom 缺少的浏览器 API 兜底，避免与业务无关的挂载失败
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

/** 构造一条模拟盘实例行；created_time 可覆盖为 null 以验证兜底 */
const makeRow = (id: number, createdTime: string | null) => ({
  id,
  name: `PAPER-${id}`,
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
  account: {
    initial_cash: 10000.0,
    cash: 10000.0,
    equity: 0.0,
    long_qty: 0.0,
    short_qty: 0.0,
    long_cost: 0.0,
    short_proceeds: 0.0,
    realized_pnl: 0.0,
    total_fee: 0.0,
  },
  has_api_key: false,
  last_result: null,
  last_error: null,
  last_tick_time: null,
  description: null,
  created_time: createdTime,
});

const rows = [makeRow(7, "2026-11-19 14:33:24"), makeRow(8, null)];

const listMock = vi.fn(async () => ({ data: { code: 0, msg: "ok", data: rows } }));
const detailMock = vi.fn(async (id: number) => ({
  data: { code: 0, msg: "ok", data: rows.find((r) => r.id === id) ?? rows[0] },
}));
const tradesMock = vi.fn(async () => ({ data: { code: 0, msg: "ok", data: [] } }));

vi.mock("@api/module_quant/live.ts", () => ({
  default: {
    list: listMock,
    detail: detailMock,
    trades: tradesMock,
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

const mountPanel = async () => {
  const LiveStrategyPanel = (await import("@/views/module_quant/components/LiveStrategyPanel.vue")).default;
  const wrapper = mount(LiveStrategyPanel, {
    props: { mode: "paper" as const },
    global: { plugins: [ElementPlus] },
  });
  await flushPromises();
  return wrapper;
};

describe("模拟盘实例列表 — 创建时间", () => {
  it("列表应包含创建时间列并展示后端 created_time", async () => {
    const wrapper = await mountPanel();

    const headers = wrapper.findAll(".el-table__header th").map((th) => th.text().trim());
    expect(headers).toContain("创建时间");

    const text = wrapper.text();
    expect(text).toContain("2026-11-19 14:33:24");
  });

  it("created_time 缺失时应回退为「-」而不是 Invalid Date", async () => {
    const wrapper = await mountPanel();

    const text = wrapper.text();
    expect(text).not.toContain("Invalid Date");
    // 第二行 created_time 为 null，应展示兜底占位
    const names = wrapper.findAll(".el-table__body-wrapper tbody tr");
    expect(names.length).toBe(2);
    const secondRow = names[1];
    expect(secondRow, "应存在第二行实例").toBeTruthy();
    expect(secondRow!.text()).toContain("-");
  });

  it("详情卡片应展示该实例的创建时间", async () => {
    const wrapper = await mountPanel();

    const detailBtn = wrapper.findAll("button").find((b) => b.text().trim() === "详情");
    expect(detailBtn, "页面应存在「详情」按钮").toBeTruthy();
    await detailBtn!.trigger("click");
    await flushPromises();

    const detailCard = wrapper.findAll(".el-card").find((c) => c.text().includes("实例详情"));
    expect(detailCard, "应渲染实例详情卡片").toBeTruthy();
    expect(detailCard!.text()).toContain("创建时间");
    expect(detailCard!.text()).toContain("2026-11-19 14:33:24");
  });
});
