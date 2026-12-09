/**
 * 平台标签栏的纯逻辑：打开集合 + 四态判定。
 *
 * 组件只负责画，判定全部放这里 —— 这样 `node --test` 能直接测，
 * 不用起浏览器。这个文件不 import 任何项目内模块，也不依赖 Vue。
 */

/** 最多同时打开几格（现在的平台数就是 3）。 */
export const MAX_TABS = 3;

/** 标签状态点的四态。 */
export type TabVisual = "running" | "done" | "error" | "idle";

/** 任务失败发生在哪一段；后端给了就用，没给就是 null。 */
export type FailedStage = "collect" | "screen" | "fill" | null;

/** 判定只需要任务里这几个字段，用结构化类型，方便测试直接造对象。 */
export interface TabTaskLike {
  state: string;
  running?: boolean;
  progress?: { done: number; total: number };
  errorMsg?: string;
  failedStage?: FailedStage;
}

/**
 * 把 localStorage 里读出来的任意值收敛成合法的打开集合。
 *
 * - 只保留当前后端确实存在的平台，去掉重复项
 * - 最多 max 格
 * - 空集合回退成一格：fallback（上次用的平台），它不可用就取第一个平台
 */
export function normalizeOpenPlatforms(
  raw: unknown,
  available: string[],
  fallback: string,
  max = MAX_TABS,
): string[] {
  const out: string[] = [];
  if (Array.isArray(raw)) {
    for (const item of raw) {
      if (typeof item !== "string") continue;
      if (!available.includes(item) || out.includes(item)) continue;
      out.push(item);
      if (out.length >= max) break;
    }
  }
  if (!out.length) {
    const first = available.includes(fallback) ? fallback : available[0] ?? "";
    if (first) out.push(first);
  }
  return out;
}

/** 加一格；已打开 / 已满 / 平台无效时原样返回（引用不变，便于判等）。 */
export function addOpenPlatform(
  open: string[],
  platform: string,
  max = MAX_TABS,
): string[] {
  if (!platform || open.includes(platform) || open.length >= max) return open;
  return [...open, platform];
}

/**
 * 关一格。**至少保留一格** —— 标签栏是平台的唯一容器，关空就没有视图可见了。
 * 只剩一格时原样返回（引用不变），调用方据此判断「没关成」。
 */
export function removeOpenPlatform(open: string[], platform: string): string[] {
  if (open.length <= 1 || !open.includes(platform)) return open;
  return open.filter((p) => p !== platform);
}

/**
 * 任务状态 → 四态。
 *
 * paused / waiting 也算「运行中」的格子：任务还活着，只是停在了某一步。
 * 它们的状态文字由 statusLabel 单独显示，不靠点的颜色区分。
 */
export function tabVisual(task: TabTaskLike | null | undefined): TabVisual {
  if (!task) return "idle";
  switch (task.state) {
    case "running":
    case "paused":
    case "waiting":
      return "running";
    case "done":
      return "done";
    case "error":
      return "error";
    default:
      return "idle";
  }
}

/** 失败段 → 标签上给人看的原因。 */
export function failedStageLabel(stage: FailedStage | undefined): string {
  switch (stage) {
    case "collect":
      return "采集失败";
    case "screen":
      return "筛选失败";
    case "fill":
      return "填充失败";
    default:
      return "异常";
  }
}

/** 后端字段可能是 snake 也可能是 camel，统一收窄成 FailedStage。 */
export function normalizeFailedStage(value: unknown): FailedStage {
  return value === "collect" || value === "screen" || value === "fill"
    ? value
    : null;
}

function truncate(text: string, max: number): string {
  return text.length > max ? `${text.slice(0, max)}…` : text;
}

/**
 * 标签上的进度文字：
 * 运行中 `32/50`、已完成 `20/20`、异常写原因、空闲 `空闲`。
 */
export function tabProgressText(task: TabTaskLike | null | undefined): string {
  if (!task) return "空闲";
  const visual = tabVisual(task);
  if (visual === "error") {
    if (task.failedStage) return failedStageLabel(task.failedStage);
    const msg = (task.errorMsg || "").trim();
    return msg ? truncate(msg, 12) : "异常";
  }
  const done = task.progress?.done ?? 0;
  const total = task.progress?.total ?? 0;
  if (visual === "running" || visual === "done") {
    if (total > 0) return `${done}/${total}`;
    return visual === "done" ? "已完成" : "运行中";
  }
  return "空闲";
}