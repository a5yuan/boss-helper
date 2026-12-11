/**
 * 统计页的纯格式化函数与刻度算法。
 *
 * 口径跟 server/stats.html 保持一致（docs/subsystems/stats.md）：
 * - token 合计 ≥ 1 万才用「万」，不足退回原始数，不出现「0.0 万」；
 * - 动作完成率没有动作时显示「—」，不显示 0%；
 * - 纵轴抬到 4 等分的整齐刻度，token 折线要能画小数万。
 */
import type { StatsRange } from "@/api";

export const RANGE_OPTIONS: { value: StatsRange; label: string }[] = [
  { value: "today", label: "今天" },
  { value: "24h", label: "24小时" },
  { value: "7d", label: "7天" },
  { value: "30d", label: "30天" },
  { value: "all", label: "全部" },
];

export const RANGE_LABEL: Record<StatsRange, string> = {
  today: "今天",
  "24h": "24小时",
  "7d": "7天",
  "30d": "30天",
  all: "全部",
};

/** 平均耗时：1 秒以内用毫秒，超过用秒（一位小数）。 */
export function formatMs(ms: number | null | undefined): string {
  if (ms == null) return "—";
  if (ms < 1000) return `${ms} ms`;
  return `${(ms / 1000).toFixed(1)} s`;
}

/** 主数字里的 token：≥ 1 万显示「25.8 万」，不足万字退回原始整数。 */
export function formatTokens(n: number | null | undefined): string {
  if (n == null) return "—";
  const value = Number(n) || 0;
  if (value >= 10000) return `${(value / 10000).toFixed(1)} 万`;
  return String(value);
}

/** 副标题里的分项：明确带「万」；为 0 时老实写 0。 */
export function formatWan(n: number | null | undefined): string {
  const value = Number(n) || 0;
  if (!value) return "0";
  const wan = value / 10000;
  if (wan < 0.05) return `${value} token`;
  return `${wan.toFixed(1)} 万`;
}

/** 动作完成率：没有动作时是「—」，不是 0%。 */
export function formatRate(rate: number | null | undefined): string {
  if (rate == null) return "—";
  return `${Math.round(rate * 100)}%`;
}

/** 柱子颜色跟随所选平台：BOSS 蓝、智联黄、小红书红，全部平台用中性紫。 */
export function platformBarColor(platform: string): string {
  switch (platform) {
    case "boss":
      return "var(--c-boss)";
    case "zhaopin":
      return "var(--c-zhaopin)";
    case "xhs":
      return "var(--c-xhs)";
    default:
      return "var(--c-all)";
  }
}

/** x 轴标签下标：太密就隔几个显示（24 个小时桶只标每 3 小时）。 */
export function xTickIndexes(count: number): number[] {
  if (count <= 0) return [];
  const step = count > 20 ? 3 : Math.ceil(count / 12);
  const out: number[] = [];
  for (let i = 0; i < count; i++) {
    if (i % step === 0 || i === count - 1) out.push(i);
  }
  return out;
}

/**
 * 把纵轴最大值抬到 4 等分的整齐刻度。
 * 步进取 1 / 2 / 2.5 / 5 / 10 × 10^n，返回值 `top` 恒为 `step * 4`。
 */
export function niceScale(maxV: number): { top: number; step: number } {
  if (!(maxV > 0)) return { top: 4, step: 1 };
  const rough = maxV / 4;
  const mag = 10 ** Math.floor(Math.log10(rough));
  const m = rough / mag;
  const nice = m <= 1 ? 1 : m <= 2 ? 2 : m <= 2.5 ? 2.5 : m <= 5 ? 5 : 10;
  const step = nice * mag;
  return { top: step * 4, step };
}
