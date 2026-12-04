/**
 * 首次向导的「就绪判定」。
 *
 * 单独抽出来是因为这是唯一有分支的逻辑：三种状态各自独立，缺一个不算全绿。
 * 组件只负责画，判定放这里才能被 node --test 覆盖。
 */

export type AiSource = "env" | "secrets" | "file" | "none" | null | undefined;

export interface ReadinessInput {
  /** /api/config 返回的浏览器路径，空串/undefined 视为没找到 */
  browserPath?: string | null;
  /** 简历库条数 */
  resumeCount?: number;
  /** /api/ai/config 的 source */
  aiSource?: AiSource;
}

export interface ReadinessRow {
  key: "browser" | "resume" | "ai";
  ok: boolean;
}

export interface Readiness {
  rows: ReadinessRow[];
  readyCount: number;
  allReady: boolean;
}

/** 三层里任意一层有值就算配好了；none / null / undefined 都是没配 */
export function isAiConfigured(source: AiSource): boolean {
  return source === "env" || source === "secrets" || source === "file";
}

export function computeReadiness(input: ReadinessInput): Readiness {
  const browserOk = !!input.browserPath && input.browserPath.trim().length > 0;
  const resumeOk = (input.resumeCount ?? 0) > 0;
  const aiOk = isAiConfigured(input.aiSource);

  const rows: ReadinessRow[] = [
    { key: "browser", ok: browserOk },
    { key: "resume", ok: resumeOk },
    { key: "ai", ok: aiOk },
  ];
  const readyCount = rows.filter((r) => r.ok).length;

  return { rows, readyCount, allReady: readyCount === rows.length };
}
