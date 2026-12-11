/**
 * 复核页用到的后端接口（原 server/review.html 里散落的 fetch 调用）。
 *
 * 单独成一个模块而不是继续堆进 @/api：复核页要的是「原样错误文本」，
 * 老页面 `api()` 在非 2xx 时 `throw new Error(await r.text())`，邮件链路的
 * `errText()` 依赖这段原文解析 FastAPI 的 detail。这里保持同样的语义。
 */
import type { AiFillStatus, Job, PlatformInfo, ResultsResponse } from "@/api";

export type ReviewStatus = "new" | "shortlisted" | "applied" | "skipped";

export interface ReviewPlatform extends PlatformInfo {
  /** email（小红书）/ chat（BOSS）；后端随 /api/platforms 下发 */
  delivery_channel?: string;
}

/** 采集结果里的岗位；小红书笔记会带 contacts / contact_tier。 */
export interface ReviewJob extends Job {
  security_id?: string;
  encrypt_job_id?: string;
  contact_tier?: "email" | "dm" | "none" | string;
  needs_contact?: boolean;
  contacts?: {
    email?: string;
    emails?: string[];
    [k: string]: unknown;
  };
}

/** tracking.json 的一条记录。状态之外还挂着 HR 回复信息。 */
export interface TrackingRecord {
  status?: ReviewStatus;
  note?: string;
  updated_at?: string;
  reply_kind?: string;
  reply_label?: string;
  reply_note?: string;
  [k: string]: unknown;
}

/** AI 计划里的一条。评分 / 理由 / 招呼语 / 投递进度都在这里。 */
export interface AiPlanItem {
  encrypt_job_id?: string;
  security_id?: string;
  title?: string;
  score?: number;
  verdict?: string;
  resume?: string;
  reasons?: string[];
  gaps?: string[];
  greeting?: string;
  status?: string;
  dispatch?: string;
  [k: string]: unknown;
}

export interface AiPlanResponse {
  ok?: boolean;
  exists?: boolean;
  file?: string;
  items?: AiPlanItem[];
  summary?: {
    total?: number;
    planned?: number;
    skipped?: number;
    excluded?: number;
  };
  error?: string;
}

export interface AiScreenResponse {
  ok: boolean;
  error?: string;
  file?: string;
  summary?: { planned?: number; skipped?: number };
  items?: AiPlanItem[];
  log?: string[];
}

export interface FocusResponse {
  ok: boolean;
  mode?: string;
  chat?: { ok?: boolean; reason?: string };
  error?: string;
}

export interface GreetResponse {
  ok: boolean;
  filled?: string;
  length?: number;
  error?: string;
}

export interface EmailDraft {
  ok?: boolean;
  to?: string;
  subject?: string;
  body?: string;
  attachments?: string[];
  links?: { github?: string; video?: string };
  warnings?: string[];
  error?: string;
  [k: string]: unknown;
}

export interface EmailPreviewResponse {
  ok?: boolean;
  draft?: EmailDraft;
  sample?: boolean;
  mailbox_url?: string;
  warnings?: string[];
  [k: string]: unknown;
}

export interface EmailSendResponse {
  ok: boolean;
  task_id?: string;
  queued?: number;
  skipped?: { job_id: string; reason: string }[];
  error?: string;
}

export interface EmailStatusResponse {
  running: boolean;
  total: number;
  done: number;
  sent: number;
  failed: number;
  results: { ok: boolean; reason?: string }[];
  dry_run?: boolean;
}

async function request<T>(url: string, init?: RequestInit): Promise<T> {
  const r = await fetch(url, init);
  if (!r.ok) throw new Error(await r.text());
  return r.json() as Promise<T>;
}

function post<T>(url: string, body: unknown): Promise<T> {
  return request<T>(url, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
}

function platformQuery(platform?: string): string {
  return platform ? `?platform=${encodeURIComponent(platform)}` : "";
}

export const reviewApi = {
  // ── 采集数据 / 投递状态 ───────────────────────────────────────────────
  getResults: (date: string | null | undefined, platform: string) => {
    const params: string[] = [];
    if (date) params.push(`date=${encodeURIComponent(date)}`);
    if (platform) params.push(`platform=${encodeURIComponent(platform)}`);
    return request<ResultsResponse>(
      "/api/results" + (params.length ? "?" + params.join("&") : ""),
    );
  },

  getTracking: (platform: string) =>
    request<Record<string, TrackingRecord>>("/api/tracking" + platformQuery(platform)),

  setTracking: (body: {
    security_id: string;
    encrypt_job_id: string;
    status: ReviewStatus;
    platform: string;
  }) => post<{ ok: boolean; error?: string; record?: TrackingRecord }>("/api/tracking", body),

  focus: (body: {
    security_id: string;
    encrypt_job_id: string;
    platform: string;
  }) => post<FocusResponse>("/api/focus", body),

  greet: (body: {
    security_id: string;
    encrypt_job_id: string;
    platform: string;
  }) => post<GreetResponse>("/api/greet", body),

  // ── AI 计划 / 筛选 / 填充 ─────────────────────────────────────────────
  aiPlan: (file: string, platform: string) =>
    request<AiPlanResponse>(
      `/api/ai/plan?file=${encodeURIComponent(file || "")}` +
        `&platform=${encodeURIComponent(platform || "")}`,
    ),

  aiScreen: (body: { file: string; platform: string }) =>
    post<AiScreenResponse>("/api/ai/screen", body),

  aiFill: (body: { file: string; platform: string }) =>
    post<{ ok: boolean; error?: string; total?: number; task_id?: string }>(
      "/api/ai/fill",
      body,
    ),

  aiFillStatus: (taskId: string) =>
    request<AiFillStatus>(
      `/api/ai/fill/status?task_id=${encodeURIComponent(taskId)}`,
    ),

  saveGreeting: (body: {
    file: string | null;
    encrypt_job_id: string;
    greeting: string;
    platform: string;
  }) => post<{ ok: boolean; item?: AiPlanItem; error?: string }>("/api/ai/greeting", body),

  // ── 邮件预览 / 发送 ───────────────────────────────────────────────────
  emailPreview: (params: URLSearchParams) =>
    request<EmailPreviewResponse>("/api/email/preview?" + params.toString()),

  emailSend: (body: {
    file: string | null;
    platform: string;
    job_ids: string[];
  }) => post<EmailSendResponse>("/api/email/send", body),

  emailStatus: (taskId: string) =>
    request<EmailStatusResponse>(
      `/api/email/status?task_id=${encodeURIComponent(taskId)}`,
    ),
};
