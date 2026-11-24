/** AI 分析研究模式与快捷提示词（纯函数，便于单测）。 */
import type { MarketKey } from "@api/module_market/index.ts";

/** 研究模式定义 */
export interface ResearchMode {
  key: string;
  label: string;
  icon: string;
}

/** 快捷提示词定义 */
export interface StarterPrompt {
  key: string;
  mode: string;
  label: string;
  prompt: string;
}

/** 研究模式列表（与参考实现的六种模式对齐） */
export function researchModes(): ResearchMode[] {
  return [
    { key: "research", label: "市场研究", icon: "global" },
    { key: "diagnosis", label: "标的诊断", icon: "line-chart" },
    { key: "technical", label: "技术分析", icon: "fund" },
    { key: "plan", label: "交易计划", icon: "profile" },
    { key: "news", label: "新闻事件", icon: "notification" },
    { key: "macro", label: "宏观数据", icon: "bank" },
  ];
}

/** 各模式的回答组织契约（附加在提问末尾约束模型输出结构） */
export function researchResponseContract(mode: string): string {
  const shared =
    "先给一句话结论，再给证据和数据；注明数据截止时间与时区，明确区分事实、推断与数据缺口。没有回测或样本证据时，不得声称胜率、成功概率或统计优势。涉及方向性交易时同时列出看多、看空和观望条件。";
  const contracts: Record<string, string> = {
    diagnosis: "按「结论、趋势与动量、关键价位、风险、下一步验证」组织；关键价位和可比数据优先使用紧凑表格。",
    technical: "按「趋势、动量、量价、支撑阻力、触发与失效条件」组织，关键数据优先使用表格。",
    plan: "按「市场偏向、入场触发、止损、止盈、风险收益比、仓位风险、观望条件」组织。最终方向确定后重新计算风险收益比；低于 1 时明确警告。",
    news: "按「已确认事实、市场解读、潜在影响、仍需验证、时间窗口」组织，并标明来源时间。",
    macro: "按「事件/数据、时间、预期与前值、影响资产、情景分析、波动风险」组织，适合时使用表格。",
    research: "按「结论、核心证据、对比表、风险与反例、下一步研究」组织。",
  };
  return `${shared} ${contracts[mode] ?? contracts.research}`;
}

/** 从标的代码与市场推导常用对照标的（用于对比类提示词） */
export function comparisonSymbols(symbol: string, market: MarketKey): string {
  const presets: Record<string, string[]> = {
    crypto: ["ETH/USDT", "SOL/USDT"],
    us_stock: ["SPY", "QQQ"],
    forex: ["EURUSD", "GBPUSD"],
    futures: ["ES", "NQ"],
    hk_stock: ["00700", "09988"],
    astock: ["600519", "000858"],
  };
  return [symbol, ...(presets[market] ?? [])].filter(Boolean).join("、");
}

/** 构造针对当前标的的快捷提示词列表 */
export function buildStarterPrompts(symbol: string, market: MarketKey): StarterPrompt[] {
  if (!symbol) return [];
  const compare = comparisonSymbols(symbol, market);
  return [
    {
      key: "diagnose",
      mode: "diagnosis",
      label: `分析 ${symbol} 当前趋势和关键价位`,
      prompt: `分析 ${symbol} 当前趋势、动量、成交量、支撑阻力、流动性和主要风险。明确说明当前更适合行动还是等待。`,
    },
    {
      key: "technical",
      mode: "technical",
      label: `${symbol} 技术面与量价结构`,
      prompt: `从趋势、动量、量价、支撑阻力角度分析 ${symbol}，给出触发与失效条件。`,
    },
    {
      key: "plan",
      mode: "plan",
      label: `${symbol} 交易计划`,
      prompt: `为 ${symbol} 制定交易计划：市场偏向、入场触发、止损、止盈、风险收益比与观望条件。`,
    },
    {
      key: "compare",
      mode: "research",
      label: `对比 ${symbol} 与 ${compare}`,
      prompt: `对比 ${compare} 的相对强弱、估值/溢价差异与主要风险，给出下一步研究建议。`,
    },
    {
      key: "news",
      mode: "news",
      label: `${symbol} 近期事件影响`,
      prompt: `梳理影响 ${symbol} 的近期事件/数据，按已确认事实、市场解读、潜在影响、仍需验证、时间窗口组织。`,
    },
    {
      key: "macro",
      mode: "macro",
      label: `宏观环境对 ${symbol} 的影响`,
      prompt: `分析当前宏观环境（利率、通胀、流动性）对 ${symbol} 的影响，给出情景分析与波动风险。`,
    },
  ];
}

/** 组装发送给 AI 的完整提问（上下文 + 用户问题 + 回答契约） */
export function composeAnalysisMessage(options: { symbol: string; market: MarketKey; mode: string; question: string }): string {
  const { symbol, market, mode, question } = options;
  const context = symbol ? `研究标的：${symbol}（市场：${market}）。` : "";
  return `${context}${question}\n\n${researchResponseContract(mode)}`;
}
