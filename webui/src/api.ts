export interface EngineConfig {
  browser_path: string;
  profile_dir: string;
  output_dir: string;
  humanize: Record<string, any>;
  running: boolean;
}

export interface PlatformInfo {
  name: string;
  display_name: string;
}

export interface StartParams {
  count: number;
  site: string;
  browser_type: string;
  safe_mode: boolean;
  fast: boolean;
  speed: "slow" | "normal" | "fast";
  new_chrome: boolean;
  tag: string | null;
  keyword_search: boolean;
  query: string;
  city_code: string | null;
  city_name: string | null;
  salary_min: number | null;
  salary_max: number | null;
  tag_sync: boolean;
  onboarding_completed?: boolean;
  job_type: string;
  degrees: string[];
  experience: string[];
  salary_fuzzy: boolean;
}

export interface City {
  label: string;
  value: string;
}

export interface Job {
  title?: string;
  company?: string;
  salary?: string;
  location?: string;
  address?: string;
  experience?: string;
  degree?: string;
  industry?: string;
  company_stage?: string;
  company_scale?: string;
  skills?: string[];
  welfare?: string[];
  job_labels?: string[];
  boss_name?: string;
  boss_title?: string;
  boss_active?: string;
  jd?: string;
  company_intro?: string;
  company_labels?: string[];
  collected_at?: string;
  [k: string]: any;
}

export interface ResultsResponse {
  jobs: Job[];
  file: string | null;
  files: string[];
}

export interface AiConfig {
  provider: string;
  base_url: string;
  model: string;
  /** 只回有没有 key，绝不回 key 本身 */
  has_key: boolean;
  /** 生效来源：环境变量 / 加密存储 / config.yaml 明文 / 都没有 */
  source: "env" | "secrets" | "file" | "none";
  ack_privacy: boolean;
  secrets_path: string;
}

export interface AiConfigPayload {
  provider?: string;
  base_url?: string;
  model?: string;
  /** 空串 / 缺省 = 不修改；清空必须走 clear_key */
  api_key?: string;
  ack_privacy?: boolean;
  clear_key?: boolean;
}

export type AiTestErrorType = "auth" | "network" | "config" | "http";

/** 测试连接的结果。成功和失败都是 HTTP 200，靠 ok / error_type 区分。 */
export interface AiTestResult {
  ok: boolean;
  latency_ms?: number;
  model?: string;
  error_type?: AiTestErrorType;
  error?: string;
}

/** 拉模型列表。拉不到一律 `models: []`（HTTP 200），前端降级成手填。 */
export interface AiModelsResult {
  ok: boolean;
  models: string[];
  error?: string;
}

async function jsonFetch<T>(url: string, options?: RequestInit): Promise<T> {
  const res = await fetch(url, {
    headers: { "Content-Type": "application/json" },
    ...options,
  });
  if (!res.ok) throw new Error(`${res.status} ${res.statusText}`);
  return res.json() as Promise<T>;
}

/**
 * 同 jsonFetch，但失败时把后端的 `error` / `detail` 原文当成异常消息抛出来。
 * 保存 AI 配置要用：400 的「请先确认隐私说明」得让用户看见，不能只剩 `400 Bad Request`。
 */
async function jsonFetchWithReason<T>(url: string, options?: RequestInit): Promise<T> {
  const res = await fetch(url, {
    headers: { "Content-Type": "application/json" },
    ...options,
  });
  const data = await res.json().catch(() => null);
  if (!res.ok) {
    const reason =
      (data && (data.error || (typeof data.detail === "string" ? data.detail : ""))) ||
      `${res.status} ${res.statusText}`;
    throw new Error(String(reason));
  }
  return data as T;
}

/** 给 stop / pause / resume / ack / status 拼上目标任务的 task_id。 */
function taskQuery(taskId?: string): string {
  return taskId ? `?task_id=${encodeURIComponent(taskId)}` : "";
}

export const api = {
  getPlatforms: () =>
    jsonFetch<{ ok: boolean; platforms: PlatformInfo[] }>("/api/platforms"),
  getConfig: (browser = "chrome") =>
    jsonFetch<EngineConfig>(`/api/config?browser_type=${browser}`),
  start: (params: StartParams) =>
    jsonFetch<{ ok: boolean; error?: string; task_id?: string }>("/api/start", {
      method: "POST",
      body: JSON.stringify(params),
    }),
  stop: (taskId?: string) =>
    jsonFetch<{ ok: boolean }>("/api/stop" + taskQuery(taskId), { method: "POST" }),
  pause: (taskId?: string) =>
    jsonFetch<{ ok: boolean }>("/api/pause" + taskQuery(taskId), { method: "POST" }),
  resume: (taskId?: string) =>
    jsonFetch<{ ok: boolean }>("/api/resume" + taskQuery(taskId), { method: "POST" }),
  getStatus: (taskId?: string) =>
    jsonFetch<{ running: boolean; state: string; progress: any; pending_action: any }>(
      "/api/status" + taskQuery(taskId)
    ),
  ack: (payload = "", taskId?: string) =>
    jsonFetch<{ ok: boolean }>("/api/ack" + taskQuery(taskId), {
      method: "POST",
      body: JSON.stringify({ payload }),
    }),
  getResults: (date?: string, outputDir?: string, platform?: string) => {
    const query = [
      date ? `date=${encodeURIComponent(date)}` : "",
      outputDir ? `output_dir=${encodeURIComponent(outputDir)}` : "",
      platform ? `platform=${encodeURIComponent(platform)}` : "",
    ]
      .filter(Boolean)
      .join("&");
    return jsonFetch<ResultsResponse>("/api/results" + (query ? "?" + query : ""));
  },
  getCities: () => jsonFetch<{ cities: City[] }>("/api/cities"),
  refreshCities: (browser = "chrome") =>
    jsonFetch<{ ok: boolean; error?: string; cities: City[] }>(
      `/api/cities/refresh?browser_type=${browser}`,
      { method: "POST" }
    ),
  saveConfig: (body: {
    browser_type: string;
    browser_path?: string | null;
    output_dir?: string | null;
  }) =>
    jsonFetch<{ ok: boolean; browser_path: string; output_dir: string }>(
      "/api/config",
      { method: "POST", body: JSON.stringify(body) }
    ),
  getStartParams: () =>
    jsonFetch<Partial<StartParams>>("/api/start-params"),
  saveStartParams: (params: Partial<StartParams>) =>
    jsonFetch<{ ok: boolean }>(
      "/api/start-params",
      { method: "POST", body: JSON.stringify(params) }
    ),
  resetStartParams: () =>
    jsonFetch<{ ok: boolean }>("/api/start-params/reset", { method: "POST" }),

  // ---- AI 配置（设置弹窗）----

  /** 生效中的 AI 配置。没有 key 字段，只有 has_key。 */
  getAiConfig: () => jsonFetch<AiConfig>("/api/ai/config"),

  /** 保存到加密存储。空 api_key = 不修改；ack_privacy 没确认过时后端回 400。 */
  saveAiConfig: (payload: AiConfigPayload) =>
    jsonFetchWithReason<{ ok: boolean; source: string }>("/api/ai/config", {
      method: "PUT",
      body: JSON.stringify(payload),
    }),

  /**
   * 发一条 max_tokens=1 的 chat 探活。
   *
   * 缺省字段走后端当前生效配置，所以界面上留空的项不用自己补。
   * 401/403 → `error_type: "auth"`，连不上 / 超时 → `"network"`，两者都是 HTTP 200。
   */
  testAiConnection: (payload: {
    base_url?: string;
    api_key?: string;
    model?: string;
  } = {}) =>
    jsonFetch<AiTestResult>("/api/ai/test", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  /**
   * 拉模型列表。只能带 base_url（密钥不进 query string），用的是已保存的 key。
   * 失败时 `models: []`，界面据此降级成手填。
   */
  listAiModels: (baseUrl?: string) =>
    jsonFetch<AiModelsResult>(
      "/api/ai/models" +
        (baseUrl ? `?base_url=${encodeURIComponent(baseUrl)}` : "")
    ),
};
