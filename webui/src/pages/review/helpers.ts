/**
 * 复核页的纯逻辑：主键、状态、筛选、联系方式角标、邮件拒绝码文案。
 *
 * 这些函数逐条对齐 server/review.html，别在这里「顺手优化」口径 —— 例如
 * `keyOf` 必须优先 encryptJobId（securityId 每次页面加载都会变）。
 */
import type { AiPlanItem, ReviewJob, TrackingRecord } from "@/utils/reviewApi";

export type ReviewFilter = "all" | "new" | "shortlisted" | "applied" | "skipped";

export const STATUS_LABEL: Record<string, string> = {
  new: "待看",
  shortlisted: "收藏",
  applied: "已投",
  skipped: "跳过",
};

export function keyOf(job: ReviewJob | null | undefined): string {
  return job?.encrypt_job_id || job?.security_id || "";
}

export function statusOf(
  job: ReviewJob,
  tracking: Record<string, TrackingRecord>,
): string {
  return tracking[keyOf(job)]?.status || "new";
}

export function idsOf(job: ReviewJob): {
  security_id: string;
  encrypt_job_id: string;
} {
  return {
    security_id: job.security_id || "",
    encrypt_job_id: job.encrypt_job_id || "",
  };
}

/** 薪资文本 → 下限（K）。解析不了按 0 算，和老页面一致。 */
export function salaryMin(salary?: string): number {
  const s = String(salary || "");
  const m = s.match(/(\d+(?:\.\d+)?)\s*-\s*(\d+(?:\.\d+)?)/);
  if (m) return parseFloat(m[1]);
  const m2 = s.match(/(\d+(?:\.\d+)?)\s*K/i);
  return m2 ? parseFloat(m2[1]) : 0;
}

/** 小红书笔记的联系邮箱：contacts.email 优先，emails 兜底。 */
export function emailOf(job: ReviewJob | null | undefined): string {
  const c = job?.contacts || {};
  if (c.email) return c.email;
  return (c.emails || [])[0] || "";
}

export function verdictText(verdict?: string): string {
  if (!verdict) return "";
  return (
    { apply: "建议投递", maybe: "可以聊聊", skip: "不建议投" }[verdict] || verdict
  );
}

/** 评分档位，决定详情页分数块的配色。 */
export function scoreClass(score?: number): string {
  if (score == null) return "";
  if (score >= 75) return "hi";
  if (score >= 55) return "mid";
  return "lo";
}

export interface ContactBadge {
  label: string;
  cls: string;
  title: string;
}

/** 列表里的投递路径角标（ADR-0012）：能不能一键发，一眼看出来。 */
export function contactBadge(job: ReviewJob): ContactBadge | null {
  if (job.contact_tier === "dm") {
    return {
      label: "站内联系",
      cls: "b-dm",
      title: "正文只写了私信/评论区，需站内联系",
    };
  }
  if (job.contact_tier === "none" || job.needs_contact) {
    return {
      label: "⚠ 无联系方式",
      cls: "b-need",
      title: "正文里没有联系方式（通常在图里），需手动找",
    };
  }
  return null;
}

export interface ContactNotice {
  text: string;
  tone: "dm" | "none";
}

/** 详情页的投递路径提示：说明这条为什么不能一键群发。 */
export function contactNotice(job: ReviewJob): ContactNotice | null {
  if (job.contact_tier === "dm") {
    return {
      text: "💬 这条笔记只写了私信/评论区，没有邮箱，需要站内联系作者。",
      tone: "dm",
    };
  }
  if (job.contact_tier === "none" || job.needs_contact) {
    return {
      text: "⚠ 正文里没有投递方式（通常截图在图片里），需要手动找联系方式后才能投递。",
      tone: "none",
    };
  }
  return null;
}

export interface ReplyBadge {
  label: string;
  cls: string;
  title?: string;
}

/** HR 回复角标：有回复直接在列表里标出来，不用点开看。 */
export function replyBadge(
  job: ReviewJob,
  tracking: Record<string, TrackingRecord>,
): ReplyBadge | null {
  const rec = tracking[keyOf(job)] || {};
  if (!rec.reply_kind) return null;
  const cls =
    rec.reply_kind === "reject"
      ? "b-skipped"
      : rec.reply_kind === "auto"
        ? "b-shortlisted"
        : "b-reply";
  return {
    label: rec.reply_label || rec.reply_kind,
    cls,
    title: rec.reply_note,
  };
}

/** AI 计划是否还有「待发」的条目（planned 且 dispatch 未 done）。 */
export function isPendingDispatch(item?: AiPlanItem): boolean {
  return !!item && item.status === "planned" && item.dispatch !== "done";
}

// 闸门拒绝码 → 中文说明：后端回的是 reason 标识符，不能直接甩给用户。
export const EMAIL_REASONS: Record<string, string> = {
  no_recipient: "这篇笔记没有邮箱",
  duplicate_recipient: "这个邮箱已经发过了",
  duplicate_domain_today: "今天已经给这家公司发过一封",
  recipient_hard_failed: "这个邮箱之前被拒收过",
  daily_limit: "今天的发送上限已用完",
  too_soon: "离上一封太近，稍后再试",
  ok: "已发送",
};

export function reasonText(reason?: string): string {
  if (!reason) return "发送失败";
  return EMAIL_REASONS[reason] || "发送失败（" + reason + "）";
}

/** fetch 抛出的 body 是原文，这里取出人话（FastAPI 的 detail）。 */
export function errText(e: unknown): string {
  const raw = String((e as { message?: string } | null)?.message || "未知错误");
  try {
    const body = JSON.parse(raw);
    if (body && body.detail) return String(body.detail);
  } catch {
    /* 不是 JSON 就用原文 */
  }
  return raw;
}

/** 附件路径只显示文件名，整条路径对用户没意义。 */
export function attachmentNames(paths?: string[]): string {
  return (
    (paths || [])
      .map((a) => String(a).split(/[\\/]/).pop())
      .filter(Boolean)
      .join("、") || "无"
  );
}
