/**
 * 「运行参数按平台分段」的唯一适配点。
 *
 * 后端任务 A4 会给 `/api/start-params` 加 `platform` 参数（query string，
 * 同时在 body 里也带一份，后端读哪边都行）。后端还没升级时这个参数被忽略，
 * 三件接口读写的是同一份全局参数 —— 前端仍然按平台缓存，行为退化成
 * 「各平台初值相同」，不会互相覆盖用户已经填好的值。
 *
 * 所有「接口带 platform」的假设只出现在这个文件里，别散到组件。
 */
import { api, type StartParams } from "@/api";

/** 读一个平台的参数；没有存过返回 null。网络/解析错误照常抛给调用方。 */
export async function loadParamsFor(
  platform: string,
): Promise<Partial<StartParams> | null> {
  const saved = await api.getStartParams(platform);
  if (!saved || typeof saved !== "object") return null;
  // 兼容后端可能返回 `{ boss: {...} }` 这种分段壳
  const scoped = (saved as Record<string, unknown>)[platform];
  if (scoped && typeof scoped === "object") {
    return scoped as Partial<StartParams>;
  }
  return saved;
}

export async function saveParamsFor(
  platform: string,
  params: StartParams,
): Promise<void> {
  await api.saveStartParams(params, platform);
}

export async function resetParamsFor(platform: string): Promise<void> {
  await api.resetStartParams(platform);
}