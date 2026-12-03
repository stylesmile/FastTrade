/**
 * 模拟盘/实盘持仓「去配置 API Key」纯逻辑单测。
 *
 * 覆盖：
 * 1. 后端“尚未配置交易所密钥”错误的判定（精确/变体/无关错误/空值）
 * 2. 密钥配置页跳转目标的选择（兼容新旧两套菜单，含兜底路径）
 */
import { describe, expect, it } from "vitest";

import {
  isMissingExchangeKeyError,
  KEY_CONFIG_FALLBACK_PATH,
  resolveKeyConfigTarget,
} from "@/views/module_quant/components/positionKeyGuard.ts";

describe("isMissingExchangeKeyError", () => {
  it("识别后端原文提示", () => {
    expect(isMissingExchangeKeyError("尚未配置交易所密钥，请先在密钥管理中添加 API Key/Secret")).toBe(true);
  });

  it("识别仅包含关键短语的变体提示", () => {
    expect(isMissingExchangeKeyError("尚未配置交易所密钥")).toBe(true);
    expect(isMissingExchangeKeyError("请先在密钥管理中添加 API Key/Secret")).toBe(true);
  });

  it("不误判其它拉取失败错误", () => {
    expect(isMissingExchangeKeyError("密钥无效或权限不足，请检查 Key/Secret")).toBe(false);
    expect(isMissingExchangeKeyError("网络请求失败，请重试")).toBe(false);
    expect(isMissingExchangeKeyError("拉取失败，请检查密钥配置")).toBe(false);
  });

  it("空值返回 false", () => {
    expect(isMissingExchangeKeyError("")).toBe(false);
    expect(isMissingExchangeKeyError(null)).toBe(false);
    expect(isMissingExchangeKeyError(undefined)).toBe(false);
  });
});

describe("resolveKeyConfigTarget", () => {
  /** 生成 hasRoute 判定：仅给定名称集合内返回 true */
  const hasRouteAmong = (...names: string[]) => (name: string) => names.includes(name);

  it("优先选择 web3 量化密钥页（与 /quant 密钥同源）", () => {
    // 三套路由都存在时，QuantKey 与持仓页同为 market=web3，应优先
    const target = resolveKeyConfigTarget(hasRouteAmong("QuantKey", "AccountWeb3", "AccountBinance"));
    expect(target).toEqual({ name: "QuantKey" });
  });

  it("无 QuantKey 时退到新菜单的 Web3 账户页", () => {
    const target = resolveKeyConfigTarget(hasRouteAmong("AccountWeb3", "AccountBinance"));
    expect(target).toEqual({ name: "AccountWeb3" });
  });

  it("仅有币安账户页时选择它（同为 binance 柜台）", () => {
    const target = resolveKeyConfigTarget(hasRouteAmong("AccountBinance"));
    expect(target).toEqual({ name: "AccountBinance" });
  });

  it("无可用路由名时回退到兜底路径", () => {
    const target = resolveKeyConfigTarget(() => false);
    expect(target).toEqual({ path: KEY_CONFIG_FALLBACK_PATH });
  });
});
