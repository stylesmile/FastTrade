/**
 * 量化模拟盘/实盘「实例详情」渲染回归测试。
 *
 * 背景：用户反馈 web3 模拟盘点击「详情」报错。经真实浏览器复现与后端接口核对，
 * detail/trades 均返回 200，详情卡片可正常渲染；为防回归，用后端真实返回结构
 * 锁定详情的渲染契约：
 *   1. 点击「详情」后渲染详情卡片，且不抛组件错误；
 *   2. 账户四项指标（净值/现金/多空/已实现盈亏）按后端字段展示；
 *   3. last_result 存在时展示最近 tick 与策略日志，不存在时整块不渲染；
 *   4. 成交流水为空时表格正常渲染，不报错。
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

/** 后端 /quant/live/detail 的真实返回结构（含 last_result 与股票日志） */
const rowWithResult = {
  id: 7,
  name: "BTS-1H-SMA",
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
  last_result: {
    mode: "paper",
    symbol: "BTCUSDT",
    interval: "1h",
    strategy: "RSI超卖反弹",
    price: 63815.805,
    equity: 10000.0,
    cash: 10000.0,
    position: { long_qty: 0.0, long_cost: 0.0, short_qty: 0.0, short_proceeds: 0.0 },
    fills: [],
    logs: ["[2026-11-19T12:00:00+00:00] 盘中风控检查（1m）：无触发"],
    rejected: [],
    unfilled: [],
    error: null,
    tick_time: "2026-11-19T12:01:05.334908+00:00",
    leverage: 1.0,
    liquidation_price: 0.0,
  },
  last_error: null,
  last_tick_time: "2026-11-19 19:56:58",
  description: null,
  created_time: "2026-11-19 14:33:24",
};

/** 从未运行过的实例：last_result 为 null */
const rowWithoutResult = {
  ...rowWithResult,
  id: 8,
  name: "NEVER-RUN",
  last_result: null,
  last_tick_time: null,
};

let currentRow: typeof rowWithResult | typeof rowWithoutResult = rowWithResult;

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

/** 挂载面板并点击「详情」，返回详情卡片与控制台错误列表 */
const openDetail = async (row: typeof rowWithResult | typeof rowWithoutResult) => {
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

  const card = wrapper.findAll(".el-card").find((c) => c.text().includes("实例详情"));
  return { wrapper, card, errors };
};

describe("实例详情 — 渲染契约", () => {
  it("点击详情应渲染详情卡片且不抛组件错误", async () => {
    const { card, errors } = await openDetail(rowWithResult);

    expect(card, "应渲染实例详情卡片").toBeTruthy();
    expect(errors).toHaveLength(0);
    expect(card!.text()).toContain("实例详情：BTS-1H-SMA");
  });

  it("详情应展示账户净值/现金/多空/已实现盈亏四项指标", async () => {
    const { card } = await openDetail(rowWithResult);
    const text = card!.text();

    expect(text).toContain("账户净值");
    expect(text).toContain("可用现金");
    expect(text).toContain("多头 / 空头");
    expect(text).toContain("已实现盈亏");
    // 数值来自后端 account 快照
    expect(text).toContain("10000.00");
    expect(text).toContain("0.0000 / 0.0000");
  });

  it("有 last_result 时展示最近 tick 价格、杠杆与策略日志", async () => {
    const { card } = await openDetail(rowWithResult);
    const text = card!.text();

    expect(text).toContain("63815.805");
    expect(text).toContain("杠杆 1x");
    expect(text).toContain("盘中风控检查（1m）：无触发");
  });

  it("last_result 为空时不渲染最近 tick 区块，且详情仍可打开", async () => {
    const { card, errors } = await openDetail(rowWithoutResult);
    const text = card!.text();

    expect(card, "未运行过的实例也应能打开详情").toBeTruthy();
    expect(errors).toHaveLength(0);
    expect(text).not.toContain("最近 tick");
    expect(text).toContain("实例详情：NEVER-RUN");
  });

  it("成交流水为空时表格正常渲染", async () => {
    const { card, errors } = await openDetail(rowWithResult);

    expect(errors).toHaveLength(0);
    expect(card!.text()).toContain("成交流水");
  });
});
