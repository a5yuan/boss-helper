import type { PromptsPayload, ResumesPayload } from "./utils/aiContentConfig";

export interface EngineConfig {
  browser_path: string;
  profile_dir: string;
  output_dir: string;
  humanize: Record<string, any>;
  running: boolean;
  /** config.yaml 解析失败的原因；正常为 null */
  config_error?: string | null;
}

export interface PlatformInfo {
  name: string;
  display_name: string;
  /** 检索条件能力：false 表示这个平台没有对应筛选维度，界面上不该出现 */
  supports_city?: boolean;
  supports_salary?: boolean;
  supports_job_nature?: boolean;
  supports_degree?: boolean;
  supports_experience?: boolean;
  /** 关键词搜索是唯一路线（小红书），关掉会停在首页干等 */
  requires_keyword_search?: boolean;
  /**
   * 推荐检索词（ADR-0012）：小红书这类笔记平台，检索词直接决定来的是招聘方
   * 还是求职者。后端下发实测有效的词，前端渲染成可点的标签。
   */
  suggested_queries?: string[];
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

// ---- 简历库与提示词（设置弹窗的另外两组）----

/** 简历库的一行。`exists` 由服务端现查，false 说明路径失效，界面要能看出来。 */
export interface AiResumeRow {
  path: string;
  label: string;
  keywords: string[];
  is_default: boolean;
  exists: boolean;
}

export interface AiResumesResult {
  ok: boolean;
  resumes: AiResumeRow[];
  /** 生效的默认简历**标签**（不是下标、不是路径） */
  default_resume: string;
}

/** 提示词当前的生效状态。`system` / `user` 已含默认值，可直接填进编辑框。 */
export interface AiPromptsSnapshot {
  system: string;
  user: string;
  is_custom_system: boolean;
  is_custom_user: boolean;
  /** 代码里的默认值，「恢复默认」比对用 */
  defaults: { system: string; user: string };
  /** 用户模板里真实用到的占位符（`string.Formatter().parse()` 算出来的） */
  placeholders: string[];
  /** 进计划缓存键用；界面上只做展示，不参与判断 */
  fingerprint: string;
}

export type AiPromptPart = "system" | "user" | "all";

/** `POST /api/ai/pick-resume` 的结果：选中给路径，取消 / 超时给 `cancelled`。 */
export interface PickResumeResult {
  ok?: boolean;
  path?: string;
  exists?: boolean;
  cancelled?: boolean;
  error?: string;
}

/**
 * 后端一次返回多条校验错误（缺占位符、标签重复）时抛这个。
 *
 * `errors` 是后端数组原样，界面必须逐条列出来——只显示第一条的话，用户改完
 * `{resume}` 保存又失败，才知道还缺 `score` / `verdict`，来回好几轮。
 */
export class AiValidationError extends Error {
  errors: string[];

  constructor(errors: string[]) {
    super(errors[0] || "保存失败");
    this.name = "AiValidationError";
    this.errors = errors;
  }
}

/** 把响应里的错误文案收集成数组：后端自定义的 errors、FastAPI 的 detail、单个 error。 */
export function extractErrors(data: any): string[] {
  if (!data) return [];
  if (Array.isArray(data.errors)) {
    return data.errors.map((e: any) => String(e ?? "").trim()).filter(Boolean);
  }
  if (Array.isArray(data.detail)) {
    return data.detail
      .map((d: any) => String(d?.msg ?? d ?? "").trim())
      .filter(Boolean);
  }
  if (typeof data.error === "string" && data.error.trim()) return [data.error.trim()];
  if (typeof data.detail === "string" && data.detail.trim()) return [data.detail.trim()];
  return [];
}

/**
 * 同 `jsonFetchWithReason`，但 400 的 `errors` 数组**原样**挂到异常上再抛。
 * 保存简历 / 提示词走这条路：短信要一条不少地摆给用户看。
 */
async function jsonFetchErrors<T>(url: string, options?: RequestInit): Promise<T> {
  const res = await fetch(url, {
    headers: { "Content-Type": "application/json" },
    ...options,
  });
  const data = await res.json().catch(() => null);
  if (!res.ok) {
    const errors = extractErrors(data);
    if (errors.length) throw new AiValidationError(errors);
    throw new Error(`${res.status} ${res.statusText}`);
  }
  return data as T;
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

/**
 * 运行参数按平台存之后，三件 `/api/start-params` 都要带平台。
 *
 * 后端还在升级的过渡期会忽略这个参数、返回全局那份 —— 前端仍按平台缓存，
 * 行为退化成「各平台初值一样」，不会互相覆盖用户已填的值。
 */
function platformQuery(platform?: string): string {
  return platform ? `?platform=${encodeURIComponent(platform)}` : "";
}

// ---- AI 筛选 / 填充（异常标签「重试」只重跑失败段）----

export interface AiScreenBody {
  /** 要筛选的采集结果文件名（jobs_*.json）；缺省取最新 */
  file?: string;
  limit?: number;
  /** 重试筛选时必须置 true，否则会复用上一次的失败缓存 */
  force?: boolean;
  platform?: string;
}

export interface AiScreenResult {
  ok: boolean;
  error?: string;
  file?: string;
  summary?: string;
  items?: any[];
  log?: string[];
}

export interface AiFillBody {
  file?: string;
  browser_type?: string;
  platform?: string;
  limit?: number;
  gap_min?: number;
  gap_max?: number;
}

export interface AiFillResult {
  ok: boolean;
  error?: string;
  total?: number;
  task_id?: string;
}

/** 注意：`ok` 在后端同时被用作「成功条数」，有状态时是数字。 */
export interface AiFillStatus {
  ok: number | boolean;
  task_id?: string;
  running: boolean;
  done: number;
  total: number;
  failed: number;
  log: string[];
  error: string | null;
  finished: boolean;
}

// ---- 自动更新（ADR-0014）----

export interface UpdateInfo {
  /** 这次检查本身是否完成；网络失败时为 false，但 HTTP 仍是 200 */
  ok: boolean;
  has_update: boolean;
  current_version: string;
  latest_version: string;
  download_url: string;
  /** 空串 = 发布缺少校验文件，界面不给「立即更新」 */
  sha256: string;
  notes: string;
  error: string;
}

export type UpdateStage =
  | "idle"
  | "checking"
  | "downloading"
  | "applying"
  | "restarting"
  | "error";

export interface UpdateStatus {
  running: boolean;
  stage: UpdateStage;
  done: number;
  total: number;
  version: string;
  error: string;
}

// ---- 投递统计（/stats 页）----
//
// 分桶在服务端做完，这里只描述形状（src/storage/stats.py:aggregate）。
// 注意 drafted 与 submitted 永远分开：BOSS 的草稿对方收不到，不能合并成「投递数」。

export type StatsRange = "today" | "24h" | "7d" | "30d" | "all";

export interface StatsBucket {
  /** 桶键：小时桶 `2026-11-25T14`，天桶 `2026-11-25` */
  key: string;
  label: string;
  submitted: number;
  drafted: number;
  skipped: number;
  ai_calls: number;
  ai_duration_ms: number;
  tokens_in: number;
  tokens_out: number;
  collects: number;
  screens: number;
  /** 该桶采集到的岗位条数（柱状图右侧那根柱） */
  collected_count: number;
  by_platform: Record<
    string,
    { submitted: number; drafted: number; skipped: number }
  >;
}

export interface StatsTotals {
  submitted: number;
  drafted: number;
  skipped: number;
  /** 真动过手但没成的次数（闸门拦下的不算） */
  failed: number;
  attempts: number;
  /** (submitted + drafted) / attempts；没有动作时为 null */
  success_rate: number | null;
  today_submitted: number;
  today_drafted: number;
  avg_duration_ms: number | null;
  ai_calls: number;
  collects: number;
  screens: number;
  tokens_in: number;
  tokens_out: number;
  /** 没配单价表时为 null —— 不编金额 */
  cost: number | null;
}

export interface StatsHeatCell {
  date: string;
  submitted: number;
  drafted: number;
  skipped: number;
  by_platform: Record<
    string,
    { submitted: number; drafted: number; skipped: number }
  >;
}

export interface StatsHeatmap {
  start: string;
  end: string;
  cells: StatsHeatCell[];
}

export interface StatsResponse {
  ok: boolean;
  error?: string;
  range: StatsRange;
  platform: string;
  granularity: "hour" | "day";
  /** 当前区间里出现过的平台（可能为空） */
  platforms: string[];
  buckets: StatsBucket[];
  totals: StatsTotals;
  heatmap: StatsHeatmap;
  event_count: number;
  /** 读取事件流时跳过的坏行数 */
  bad_lines?: number;
}

export const api = {
  getPlatforms: () =>
    jsonFetch<{ ok: boolean; platforms: PlatformInfo[] }>("/api/platforms"),

  getStats: (range: StatsRange, platform: string) =>
    jsonFetch<StatsResponse>(
      "/api/stats" +
        `?range=${encodeURIComponent(range)}` +
        `&platform=${encodeURIComponent(platform)}`
    ),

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
    jsonFetch<{
      running: boolean;
      state: string;
      progress: any;
      pending_action: any;
      /** 失败段（ADR-0013）；老后端没有这个字段 */
      failed_stage?: string;
    }>("/api/status" + taskQuery(taskId)),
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
  getStartParams: (platform?: string) =>
    jsonFetch<Partial<StartParams>>("/api/start-params" + platformQuery(platform)),
  /** 平台同时放 query 和 body：后端在哪一边读都能生效。 */
  saveStartParams: (params: Partial<StartParams>, platform?: string) =>
    jsonFetch<{ ok: boolean }>("/api/start-params" + platformQuery(platform), {
      method: "POST",
      body: JSON.stringify(platform ? { ...params, platform } : params),
    }),
  resetStartParams: (platform?: string) =>
    jsonFetch<{ ok: boolean }>("/api/start-params/reset" + platformQuery(platform), {
      method: "POST",
    }),

  // ---- AI 筛选 / 填充 ----

  aiScreen: (body: AiScreenBody) =>
    jsonFetch<AiScreenResult>("/api/ai/screen", {
      method: "POST",
      body: JSON.stringify(body),
    }),

  aiFill: (body: AiFillBody) =>
    jsonFetch<AiFillResult>("/api/ai/fill", {
      method: "POST",
      body: JSON.stringify(body),
    }),

  aiFillStatus: (taskId: string) =>
    jsonFetch<AiFillStatus>(
      `/api/ai/fill/status?task_id=${encodeURIComponent(taskId)}`,
    ),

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

  // ---- 提示词（系统提示词 + 用户模板）----

  /** 当前**生效**的提示词（默认或覆盖），直接填编辑框。 */
  getAiPrompts: () => jsonFetch<AiPromptsSnapshot>("/api/ai/prompts"),

  /**
   * 保存提示词，只发改过的那一半（`undefined` = 这一半不动）。
   * 占位符校验不过时后端回 400 + `errors`，这里抛 `AiValidationError`，界面逐条显示。
   */
  saveAiPrompts: (payload: PromptsPayload) =>
    jsonFetchErrors<{ ok: boolean } & AiPromptsSnapshot>("/api/ai/prompts", {
      method: "PUT",
      body: JSON.stringify(payload),
    }),

  /** 恢复默认 = 让后端删掉覆盖文件（不是写一份默认文本进去）。 */
  resetAiPrompts: (part: AiPromptPart) =>
    jsonFetchErrors<{ ok: boolean; removed: string[] } & AiPromptsSnapshot>(
      "/api/ai/prompts/reset",
      { method: "POST", body: JSON.stringify({ part }) }
    ),

  // ---- 简历库（路径引用，不复制文件）----

  getAiResumes: () => jsonFetch<AiResumesResult>("/api/ai/resumes"),

  /** 整表覆盖。不存在的路径**允许保存**（用户常常先录进去再放文件），只是列表标 `exists:false`。 */
  saveAiResumes: (payload: ResumesPayload) =>
    jsonFetchErrors<AiResumesResult>("/api/ai/resumes", {
      method: "PUT",
      body: JSON.stringify(payload),
    }),

  // ---- 自动更新（ADR-0014）----

  /** 启动时查一次是否有新版本；失败也只是「这次没查到」，不提示。 */
  checkUpdate: (signal?: AbortSignal) =>
    jsonFetch<UpdateInfo>("/api/update/check", { signal }),

  /** 起后台下载；真正的换包与重启由后端完成。 */
  applyUpdate: () =>
    jsonFetch<{ ok: boolean; error?: string }>("/api/update/apply", {
      method: "POST",
    }),

  /** 下载进度轮询。stage 到 restarting 后主进程会退出。 */
  updateStatus: () => jsonFetch<UpdateStatus>("/api/update/status"),

  /**
   * 弹 Windows 系统文件对话框选简历，只回路径。
   *
   * 后端会**阻塞**到用户关掉对话框（硬超时 120 秒），所以客户端多留 5 秒兜底：
   * 请求要是永远不返回，按钮会一直卡在「等待选择…」。超时抛出明确文案，
   * 既不能静默当成取消，也不能让界面没反应。
   */
  pickResumeFile: async (): Promise<PickResumeResult> => {
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), PICK_RESUME_TIMEOUT_MS);
    try {
      return await jsonFetchErrors<PickResumeResult>("/api/ai/pick-resume", {
        method: "POST",
        signal: controller.signal,
      });
    } catch (e) {
      if ((e as Error)?.name === "AbortError") {
        throw new Error(PICK_RESUME_TIMEOUT_HINT);
      }
      throw e;
    } finally {
      clearTimeout(timer);
    }
  },
};

/** 后端硬超时 120 秒，客户端等 125 秒再判死，正常情况下都是后端先回。 */
export const PICK_RESUME_TIMEOUT_MS = 125_000;

/** 超时提示：说清楚「等的是谁、等了多久、现在算什么结果」。 */
export const PICK_RESUME_TIMEOUT_HINT = "等了 120 秒没选，已取消";

// ── 邮件设置（ADR-0010）────────────────────────────────────────────────
export interface EmailAttachmentInfo {
  path: string;
  name: string;
  size: number;
  exists: boolean;
}

export interface EmailSettings {
  ok: boolean;
  user: string;
  sender_name: string;
  github: string;
  host: string;
  port: number;
  use_tls: boolean;
  /** 只回有没有授权码，绝不回授权码本身 */
  has_password: boolean;
  /** env / secrets / file / none */
  source: string;
  /** 环境变量覆盖时，界面上改的值不生效 */
  env_override: boolean;
  env_keys: string[];
  suggestion: {
    recognized: boolean;
    host: string;
    port: number;
    use_tls: boolean;
    help_text: string;
    help_url: string;
  };
  demo_video: EmailAttachmentInfo;
  showcase_image: EmailAttachmentInfo;
  limits: { video_mb: number; image_mb: number };
  secret_store_error: string;
}

export interface EmailTestResult {
  ok: boolean;
  reason: string;
  error?: string;
  elapsed?: number;
}

export interface EmailSavePayload {
  user?: string;
  sender_name?: string;
  github?: string;
  host?: string;
  port?: number;
  use_tls?: boolean;
  password?: string;
  test?: boolean;
}

export const emailApi = {
  settings: () => jsonFetch<EmailSettings>("/api/email/settings"),

  save: (payload: EmailSavePayload) =>
    jsonFetch<{ ok: boolean; error?: string; warnings: string[]; test?: EmailTestResult }>(
      "/api/email/settings",
      { method: "POST", body: JSON.stringify(payload) },
    ),

  test: (payload: EmailSavePayload = {}) =>
    jsonFetchWithReason<EmailTestResult>("/api/email/test", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  pick: (kind: "video" | "image") =>
    jsonFetchErrors<{ ok?: boolean; cancelled?: boolean; error?: string } & EmailAttachmentInfo>(
      "/api/email/attachment/pick",
      { method: "POST", body: JSON.stringify({ kind }) },
    ),

  remove: (kind: "video" | "image") =>
    jsonFetch<{ ok: boolean; deleted: boolean }>("/api/email/attachment/remove", {
      method: "POST",
      body: JSON.stringify({ kind }),
    }),
};

/** 上传简历 PDF：后端复制进简历目录并抽文本（ADR-0010 的延伸）。 */
export interface ResumeUploadResult {
  ok: boolean;
  cancelled?: boolean;
  error?: string;
  entry?: { label: string; path: string; keywords: string[] };
  needs_text?: boolean;
  chars?: number;
}

export const resumeApi = {
  upload: () =>
    jsonFetchWithReason<ResumeUploadResult>("/api/ai/resume/upload", { method: "POST" }),

  saveText: (path: string, text: string) =>
    jsonFetchWithReason<{ ok: boolean; chars?: number; error?: string }>(
      "/api/ai/resume/text",
      { method: "POST", body: JSON.stringify({ path, text }) },
    ),
};
