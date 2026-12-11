<script setup lang="ts">
/**
 * 复核页（ADR-0018）：AI 打分 + 填招呼语 + 发邮件。
 *
 * 从 server/review.html（917 行原生 JS）整体重写而来。行为口径逐条对齐老页面：
 * - 主键是 encryptJobId，securityId 只做兜底；
 * - 「只看有邮箱」默认开启（ADR-0012）；
 * - 邮件平台只露「一键发送邮件 N」，站内沟通平台只露「批量填」；
 * - 发邮件前必须人工确认，闸门阈值不复制到前端。
 *
 * 平台跟随顶部的常驻标签栏（ADR-0013/0018）：页面读 engine.params.site，
 * 自己下拉框选平台也走 engine.selectPlatform，两处永远同步。
 */
import { computed, onBeforeUnmount, onMounted, reactive, ref, watch } from "vue";
import { emailApi } from "@/api";
import { useEngine } from "@/stores/engine";
import { useNav } from "@/composables/useNav";
import { GlassSelect } from "@/ui";
import {
  reviewApi,
  type AiPlanItem,
  type EmailDraft,
  type ReviewJob,
  type ReviewPlatform,
  type ReviewStatus,
  type TrackingRecord,
} from "@/utils/reviewApi";
import ReviewList from "./review/ReviewList.vue";
import ReviewDetail from "./review/ReviewDetail.vue";
import {
  attachmentNames,
  emailOf,
  errText,
  idsOf,
  isPendingDispatch,
  keyOf,
  reasonText,
  salaryMin,
  statusOf,
  type ReviewFilter,
} from "./review/helpers";

const engine = useEngine();
const { activePage } = useNav();

// ── 列表 / 筛选状态（对齐老 state 对象）──────────────────────────────────
const jobs = ref<ReviewJob[]>([]);
const tracking = ref<Record<string, TrackingRecord>>({});
const filter = ref<ReviewFilter>("all");
const q = ref("");
const smin = ref<number | null>(null);
const excl = ref("");
const idx = ref(-1);
const files = ref<string[]>([]);
const file = ref<string | null>(null);
const onlyMail = ref(true);

// ── AI 计划 ─────────────────────────────────────────────────────────────
const aiItems = ref<Record<string, AiPlanItem>>({});
const aiExists = ref(false);
const aiBusy = ref(false);
const fillRunning = ref(false);
const fillDone = ref(0);
const fillTotal = ref(0);

// ── 邮件 ────────────────────────────────────────────────────────────────
const emailDraft = ref<EmailDraft | null>(null);
const emailBusy = ref(false);
const emailReady = ref(false);
const emailReadyChecked = ref(false);
const MAILBOX_URL = ref("https://mail.qq.com/");

interface EmailRow {
  ok: boolean;
  text: string;
}

interface EmailOverride {
  label: string;
  disabled: boolean;
  hint: string;
}

const emailModal = reactive({
  open: false,
  mode: "preview" as "preview" | "batch",
  title: "邮件草稿预览",
  sample: false,
  loading: false,
  bodyText: "",
  errorLabel: "",
  errorText: "",
  resultRows: [] as EmailRow[],
  resultTitle: "",
  mailboxSent: 0,
  override: null as EmailOverride | null,
});

// ── 平台 ────────────────────────────────────────────────────────────────
const platform = computed(() => engine.params.site);
const platforms = computed(() => engine.platforms as ReviewPlatform[]);
const platformOptions = computed(() =>
  platforms.value.map((p) => ({ label: p.display_name || p.name, value: p.name })),
);
/** 投递渠道：后端随 /api/platforms 下发，取不到按站内沟通算。 */
const channel = computed(() => {
  const p = platforms.value.find((x) => x.name === platform.value);
  return p?.delivery_channel || "chat";
});
const fileOptions = computed(() => files.value.map((f) => ({ label: f, value: f })));

// ── 列表计算 ────────────────────────────────────────────────────────────
const list = computed(() => {
  const query = q.value.trim().toLowerCase();
  const ex = excl.value
    .split(/[,，\s]+/)
    .filter(Boolean)
    .map((s) => s.toLowerCase());
  return jobs.value.filter((j) => {
    // ADR-0012：无邮箱的笔记默认不进可投队列；开关打开时仍能看见
    if (onlyMail.value && !emailOf(j)) return false;
    const st = statusOf(j, tracking.value);
    if (filter.value !== "all" && st !== filter.value) return false;
    if (smin.value != null && salaryMin(j.salary) < smin.value) return false;
    const hay = [j.title, j.company, j.jd, j.skills].join(" ").toLowerCase();
    if (query && !hay.includes(query)) return false;
    if (ex.length && ex.some((w) => hay.includes(w))) return false;
    return true;
  });
});

const currentJob = computed(() => list.value[idx.value] ?? null);
const currentAi = computed(() =>
  currentJob.value ? aiItems.value[keyOf(currentJob.value)] || null : null,
);

watch(list, (l) => {
  if (idx.value >= l.length) idx.value = l.length - 1;
  else if (idx.value < 0 && l.length) idx.value = 0;
});

// 筛选条件一变就回到第一条（老页面同样处理）
watch([q, smin, excl, filter, onlyMail], () => {
  idx.value = 0;
});

const stats = computed(() => {
  const counts: Record<string, number> = { new: 0, shortlisted: 0, applied: 0, skipped: 0 };
  jobs.value.forEach((j) => {
    const st = statusOf(j, tracking.value);
    counts[st] = (counts[st] || 0) + 1;
  });
  return {
    total: jobs.value.length,
    mailable: jobs.value.filter((j) => emailOf(j)).length,
    new: counts.new || 0,
    shortlisted: counts.shortlisted || 0,
    applied: counts.applied || 0,
    skipped: counts.skipped || 0,
  };
});

const emptyListText = computed(() => {
  if (!jobs.value.length) return "还没有采集数据，先跑一次采集";
  if (onlyMail.value) {
    return "这批笔记里没有留邮箱的（切掉「只看有邮箱」可以看站内联系 / 无联系方式的那批）";
  }
  return "没有符合条件的岗位";
});

// ── 待投递 / 按钮状态 ────────────────────────────────────────────────────
const pendingEmailJobs = computed(() =>
  jobs.value.filter((j) => {
    const sid = keyOf(j);
    if (!sid || !emailOf(j)) return false;
    if (statusOf(j, tracking.value) === "applied") return false;
    return isPendingDispatch(aiItems.value[sid]);
  }),
);
const pendingCount = computed(() => pendingEmailJobs.value.length);

const pendingFillCount = computed(
  () => Object.values(aiItems.value).filter(isPendingDispatch).length,
);

const fillLabel = computed(() =>
  fillRunning.value ? `填充中 ${fillDone.value}/${fillTotal.value}…` : "批量填",
);
const sendAllLabel = computed(() =>
  pendingCount.value ? `一键发送邮件 ${pendingCount.value}` : "一键发送邮件",
);
const sendAllDisabled = computed(
  () => aiBusy.value || emailBusy.value || pendingCount.value === 0,
);
const sendAllTitle = computed(() =>
  pendingCount.value
    ? `把计划里这 ${pendingCount.value} 条带邮箱的岗位逐封发出（发送前确认，一封都不能撤回）`
    : "没有带邮箱的待发岗位：先跑 AI 筛选，或这批笔记没留邮箱",
);

// 发送按钮三态：无邮箱禁用、发送中禁用、其余可点
const sendState = computed<EmailOverride>(() => {
  if (emailModal.override) return emailModal.override;
  if (emailBusy.value) {
    return { label: "发送中…", disabled: true, hint: "正在发送，先别关页面。" };
  }
  const job = currentJob.value;
  if (!job) {
    return { label: "发送这封", disabled: true, hint: "先选一个岗位。" };
  }
  if (!emailOf(job)) {
    return { label: "这篇笔记没有邮箱", disabled: true, hint: "这篇笔记没有邮箱" };
  }
  if (emailDraft.value && emailDraft.value.ok === false) {
    return {
      label: "发送这封",
      disabled: true,
      hint: "草稿生成失败：" + (emailDraft.value.error || "未知原因"),
    };
  }
  if (emailReadyChecked.value && !emailReady.value) {
    return {
      label: "先配置发件邮箱",
      disabled: true,
      hint: "还没填发件邮箱和授权码。去 设置 → 邮件 填好再来。",
    };
  }
  return {
    label: "发送这封",
    disabled: false,
    hint: "发送前会先确认收件人、主题和附件。",
  };
});

const preview = computed(() => {
  const d = emailDraft.value;
  if (!d || d.ok === false) return null;
  const job = currentJob.value;
  const jobEmail = emailOf(job);
  const links = d.links || {};
  return {
    to: jobEmail || d.to || "无",
    toMissing: !jobEmail,
    subject: d.subject || "",
    body: d.body || "",
    attachments: attachmentNames(d.attachments),
    github: links.github || "无",
    video: links.video || "无",
    warnings: d.warnings || [],
  };
});

// ── 提示条 ──────────────────────────────────────────────────────────────
const toast = reactive({ msg: "", kind: "", visible: false });
let toastTimer: number | undefined;

function showToast(msg: string, kind: "" | "ok" | "err" = "") {
  toast.msg = msg;
  toast.kind = kind;
  toast.visible = true;
  if (toastTimer) window.clearTimeout(toastTimer);
  toastTimer = window.setTimeout(() => {
    toast.visible = false;
  }, 3200);
}

// ── 数据加载 ────────────────────────────────────────────────────────────
let loadToken = 0;

function applyAiItems(items?: AiPlanItem[]) {
  const map: Record<string, AiPlanItem> = {};
  (items || []).forEach((it) => {
    if (it.encrypt_job_id) map[it.encrypt_job_id] = it;
  });
  aiItems.value = map;
}

async function loadAiPlan() {
  try {
    const r = await reviewApi.aiPlan(file.value || "", platform.value);
    aiExists.value = !!r.exists;
    applyAiItems(r.items);
  } catch {
    /* 没跑过就忽略 */
  }
}

async function loadFile(name: string) {
  const token = ++loadToken;
  try {
    const res = await reviewApi.getResults(name, platform.value);
    if (token !== loadToken) return;
    jobs.value = (res.jobs || []) as ReviewJob[];
    file.value = res.file;
    files.value = res.files || [];
    idx.value = 0;
    await loadAiPlan();
  } catch (e) {
    showToast("加载文件失败: " + (e as Error).message, "err");
  }
}

/** 切平台后重拉该平台的岗位与投递状态。 */
async function loadPlatformData() {
  const p = platform.value;
  if (!p) return;
  const token = ++loadToken;
  try {
    const [res, tr] = await Promise.all([
      reviewApi.getResults(undefined, p),
      reviewApi.getTracking(p),
    ]);
    if (token !== loadToken) return;
    jobs.value = (res.jobs || []) as ReviewJob[];
    tracking.value = tr || {};
    file.value = res.file;
    files.value = res.files || [];
    idx.value = -1;
    if (!jobs.value.length) {
      aiExists.value = false;
      aiItems.value = {};
      return;
    }
    await loadAiPlan();
  } catch (e) {
    if (token === loadToken) showToast("切换平台失败: " + (e as Error).message, "err");
  }
}

watch(
  platform,
  (p) => {
    if (!p) return;
    void loadPlatformData();
  },
  { immediate: true },
);

// 页面在 SPA 里是常驻的（v-show）：每次切回复核页都刷新一次，
// 否则在设置里刚配好发件邮箱、或采集刚跑完，看到的还是进来时的旧状态。
watch(activePage, (p) => {
  if (p !== "review") return;
  void checkEmailReady();
  void loadPlatformData();
});

// ── 列表 / 筛选交互 ─────────────────────────────────────────────────────
function selectJob(i: number) {
  idx.value = i;
}

function toggleOnlyMail() {
  onlyMail.value = !onlyMail.value;
}

function onSminInput(e: Event) {
  const v = (e.target as HTMLInputElement).value;
  smin.value = v ? parseFloat(v) : null;
}

function onPlatformSelect(v: string) {
  if (v && v !== platform.value) engine.selectPlatform(v);
}

// ── 状态 / 定位 / 招呼语 ────────────────────────────────────────────────
async function setStatus(status: ReviewStatus) {
  const job = currentJob.value;
  if (!job) return;
  const sid = keyOf(job);
  if (!sid) {
    showToast("这条记录没有稳定 ID，无法保存状态", "err");
    return;
  }
  try {
    const r = await reviewApi.setTracking({
      ...idsOf(job),
      status,
      platform: platform.value,
    });
    if (r.ok === false) {
      showToast("保存失败: " + (r.error || "未知"), "err");
      return;
    }
    tracking.value = {
      ...tracking.value,
      [sid]: { ...(tracking.value[sid] || {}), status },
    };
    showToast(`已标记为「${status}」`, "ok");
    if (status === "skipped" || status === "applied") {
      idx.value = Math.min(idx.value, list.value.length - 1);
    }
  } catch (e) {
    showToast("保存失败: " + (e as Error).message, "err");
  }
}

async function focusJob() {
  const job = currentJob.value;
  if (!job) return;
  const sid = keyOf(job);
  if (!sid) {
    showToast("缺少岗位 ID", "err");
    return;
  }
  try {
    const r = await reviewApi.focus({ ...idsOf(job), platform: platform.value });
    if (!r.ok) {
      showToast("定位失败: " + (r.error || "未知"), "err");
      return;
    }
    if (r.chat && r.chat.ok) {
      showToast("已定位并点击「立即沟通」，聊天窗已打开", "ok");
    } else {
      showToast(
        "已定位，但没点到「立即沟通」" + (r.chat?.reason ? "：" + r.chat.reason : ""),
        "err",
      );
    }
  } catch (e) {
    showToast("定位失败: " + (e as Error).message, "err");
  }
}

async function greet() {
  const job = currentJob.value;
  if (!job) return;
  const sid = keyOf(job);
  if (!sid) {
    showToast("缺少岗位 ID", "err");
    return;
  }
  try {
    const r = await reviewApi.greet({ ...idsOf(job), platform: platform.value });
    showToast(
      r.ok ? "已填入输入框：" + (r.filled || "") : "填充失败: " + (r.error || "未知"),
      r.ok ? "ok" : "err",
    );
  } catch (e) {
    showToast("填充失败: " + (e as Error).message, "err");
  }
}

async function saveGreeting(id: string, text: string) {
  try {
    const r = await reviewApi.saveGreeting({
      file: file.value,
      encrypt_job_id: id,
      greeting: text,
      platform: platform.value,
    });
    if (r.ok) {
      const cur = aiItems.value[id];
      if (cur) {
        aiItems.value = {
          ...aiItems.value,
          [id]: { ...cur, greeting: r.item?.greeting ?? text },
        };
      }
      showToast("招呼语已保存", "ok");
    } else {
      showToast("保存失败: " + (r.error || ""), "err");
    }
  } catch (e) {
    showToast("保存失败: " + (e as Error).message, "err");
  }
}

// ── AI 筛选 / 批量填 ────────────────────────────────────────────────────
async function aiScreen() {
  if (aiBusy.value) return;
  if (!file.value) {
    showToast("先选一个采集文件", "err");
    return;
  }
  aiBusy.value = true;
  showToast("AI 筛选中，20 条大约 30 秒…");
  try {
    const r = await reviewApi.aiScreen({ file: file.value, platform: platform.value });
    if (!r.ok) {
      showToast("筛选失败: " + (r.error || ""), "err");
      return;
    }
    aiExists.value = true;
    applyAiItems(r.items);
    const sm = r.summary || {};
    showToast(`筛完：${sm.planned || 0} 条可投 / ${sm.skipped || 0} 条跳过`, "ok");
  } catch (e) {
    showToast("筛选失败: " + (e as Error).message, "err");
  } finally {
    aiBusy.value = false;
  }
}

let fillTimer: number | undefined;

function pollFill(taskId: string) {
  if (fillTimer) window.clearInterval(fillTimer);
  fillTimer = window.setInterval(async () => {
    try {
      const st = await reviewApi.aiFillStatus(taskId);
      fillDone.value = st.done || 0;
      fillTotal.value = st.total || fillTotal.value;
      if (!st.running && st.finished) {
        if (fillTimer) window.clearInterval(fillTimer);
        fillTimer = undefined;
        aiBusy.value = false;
        fillRunning.value = false;
        const okCount = typeof st.ok === "number" ? st.ok : st.done;
        showToast(
          `填充完成：成功 ${okCount} / 失败 ${st.failed}` + (st.error ? " · " + st.error : ""),
          st.failed ? "err" : "ok",
        );
        await loadAiPlan();
      }
    } catch {
      /* 忽略单次失败 */
    }
  }, 1500);
}

async function aiFill() {
  if (aiBusy.value) return;
  if (!file.value) {
    showToast("先选一个采集文件", "err");
    return;
  }
  const n = pendingFillCount.value;
  if (!n) {
    showToast("没有待填充的岗位，先跑 AI 筛选", "err");
    return;
  }
  if (
    !window.confirm(
      `将对 ${n} 条岗位点「立即沟通」并填入招呼语（不会发送）。\n会真实产生沟通记录，继续？`,
    )
  ) {
    return;
  }

  aiBusy.value = true;
  fillRunning.value = true;
  fillDone.value = 0;
  fillTotal.value = n;
  try {
    const r = await reviewApi.aiFill({ file: file.value, platform: platform.value });
    if (!r.ok) {
      showToast("启动失败: " + (r.error || ""), "err");
      aiBusy.value = false;
      fillRunning.value = false;
      return;
    }
    if (!r.task_id) {
      showToast("启动失败：服务端没有返回任务号", "err");
      aiBusy.value = false;
      fillRunning.value = false;
      return;
    }
    showToast(`开始填充 ${r.total ?? n} 条…`);
    pollFill(r.task_id);
  } catch (e) {
    showToast("启动失败: " + (e as Error).message, "err");
    aiBusy.value = false;
    fillRunning.value = false;
  }
}

// ── 邮件 ────────────────────────────────────────────────────────────────
async function checkEmailReady() {
  try {
    const cfg = await emailApi.settings();
    emailReady.value = Boolean(cfg.user && cfg.has_password);
    if (cfg.source === "none") emailReady.value = false;
  } catch {
    // 读不到就当没配：宁可多提示一次，也别让人点了发送才发现
    emailReady.value = false;
  }
  emailReadyChecked.value = true;
}

function openEmailPreview() {
  Object.assign(emailModal, {
    open: true,
    mode: "preview",
    title: "邮件草稿预览",
    sample: true,
    loading: true,
    bodyText: "",
    errorLabel: "",
    errorText: "",
    resultRows: [],
    resultTitle: "",
    mailboxSent: 0,
    override: null,
  });
  emailDraft.value = null;
  void loadEmailPreview();
}

function closeEmailPreview() {
  emailModal.open = false;
}

async function loadEmailPreview() {
  const job = currentJob.value;
  const params = new URLSearchParams();
  if (file.value) params.set("file", file.value);
  if (job && keyOf(job)) params.set("job_id", keyOf(job));
  params.set("platform", platform.value || "xhs");
  try {
    const r = await reviewApi.emailPreview(params);
    // 接口同时兼容 {draft:{...}} 与平铺的旧形状
    const d: EmailDraft = r.draft || (r as unknown as EmailDraft);
    if (r.mailbox_url) MAILBOX_URL.value = r.mailbox_url;
    emailDraft.value = d;
    emailModal.sample = !!r.sample;
    emailModal.loading = false;
    if (d.ok === false) {
      emailModal.errorLabel = "无法生成草稿";
      emailModal.errorText = d.error || "未知原因";
    }
  } catch (e) {
    emailDraft.value = null;
    emailModal.loading = false;
    const msg = (e as Error).message;
    emailModal.errorLabel = "错误";
    emailModal.errorText = /40[45]/.test(msg)
      ? "服务端未实现预览接口（" + msg + "）"
      : errText(e);
  }
}

/** 确认框把收件人、主题、附件名摆出来，避免发错。 */
function confirmSend(job: ReviewJob): boolean {
  const d = emailDraft.value || {};
  return window.confirm(
    `确认发送这封邮件？\n\n收件人：${emailOf(job)}\n主题：${d.subject || ""}\n附件：${attachmentNames(
      d.attachments,
    )}\n\n邮件发出去不能撤回。`,
  );
}

async function pollEmailTask(taskId: string, minutes = 5) {
  const deadline = Date.now() + minutes * 60 * 1000;
  while (Date.now() < deadline) {
    let st;
    try {
      st = await reviewApi.emailStatus(taskId);
    } catch (e) {
      emailModal.resultRows = [
        { ok: false, text: "查询发送状态失败：" + (e as Error).message },
      ];
      return;
    }
    const total = st.total || 1;
    const done = st.done || 0;
    const rows: EmailRow[] = (st.results || []).map((x) => ({
      ok: !!x.ok,
      text: x.ok ? "" : reasonText(x.reason),
    }));
    emailModal.resultTitle = `已发 ${done} / ${total}`;
    emailModal.resultRows = rows;
    if (st.running) {
      await new Promise((r) => setTimeout(r, 1200));
      continue;
    }
    emailModal.mailboxSent = st.sent || 0;
    return;
  }
  emailModal.resultRows = [{ ok: false, text: "等待超时，刷新页面查看发送结果" }];
}

async function sendEmail() {
  if (emailBusy.value) return;
  const job = currentJob.value;
  if (!job) {
    showToast("先选一个岗位", "err");
    return;
  }
  if (!emailOf(job)) {
    showToast("这篇笔记没有邮箱", "err");
    return;
  }
  if (!confirmSend(job)) return;

  emailBusy.value = true;
  emailModal.resultRows = [];
  emailModal.resultTitle = "";
  emailModal.mailboxSent = 0;
  try {
    const r = await reviewApi.emailSend({
      file: file.value,
      platform: platform.value,
      job_ids: [keyOf(job)],
    });
    if (!r.ok) {
      emailModal.resultRows = [{ ok: false, text: `发送失败：${r.error || "未知错误"}` }];
      return;
    }
    if (r.skipped?.length) {
      emailModal.resultRows = r.skipped.map((s) => ({
        ok: false,
        text: reasonText(s.reason),
      }));
      return;
    }
    if (!r.task_id) {
      emailModal.resultRows = [{ ok: false, text: "发送失败：服务端没有返回任务号" }];
      return;
    }
    await pollEmailTask(r.task_id);
  } catch (e) {
    const msg = (e as Error).message;
    emailModal.resultRows = [
      {
        ok: false,
        text: `发送失败：${
          /40[45]/.test(msg) ? `服务端还没有发送接口（${msg}）` : errText(e)
        }`,
      },
    ];
  } finally {
    emailBusy.value = false;
  }
}

/** 批量发送时把弹窗换成进度面板（进度由 pollEmailTask 往里填）。 */
function openBatchPanel(title: string) {
  emailDraft.value = null;
  Object.assign(emailModal, {
    open: true,
    mode: "batch",
    title,
    sample: false,
    loading: false,
    bodyText: "发送中…",
    errorLabel: "",
    errorText: "",
    resultRows: [],
    resultTitle: "",
    mailboxSent: 0,
    override: {
      label: "批量发送中…",
      disabled: true,
      hint: "发送期间别关页面。",
    },
  });
}

/**
 * 一键发送：邮件通道的「投递」就是这一下。
 * 发送闸门全在后端，前端只负责确认和展示，不复制一份阈值。
 */
async function sendAllEmails() {
  if (emailBusy.value) return;
  const jobsToSend = pendingEmailJobs.value;
  if (!jobsToSend.length) {
    showToast("没有带邮箱的待发岗位，先跑 AI 筛选", "err");
    return;
  }
  const head = jobsToSend
    .slice(0, 5)
    .map((j) => "· " + String(j.title || "").slice(0, 20) + " → " + emailOf(j))
    .join("\n");
  const more = jobsToSend.length > 5 ? "\n… 还有 " + (jobsToSend.length - 5) + " 封" : "";
  if (
    !window.confirm(
      `将逐封发送 ${jobsToSend.length} 封求职邮件（每封间隔约 60 秒）：\n\n${head}${more}\n\n邮件发出不能撤回。重复收件人、同公司当天第二封、超每日上限的会被闸门拦掉。继续？`,
    )
  ) {
    return;
  }

  emailBusy.value = true;
  openBatchPanel(`批量发送 0 / ${jobsToSend.length}`);
  try {
    const r = await reviewApi.emailSend({
      file: file.value,
      platform: platform.value,
      job_ids: jobsToSend.map(keyOf),
    });
    if (!r.ok) {
      emailModal.resultRows = [{ ok: false, text: `发送失败：${r.error || "未知错误"}` }];
      return;
    }
    const skipped = (r.skipped || []).filter((x) => x.reason !== "job_not_found");
    if (skipped.length) {
      emailModal.resultRows = skipped.map((x) => ({
        ok: false,
        text: reasonText(x.reason),
      }));
    }
    if (!r.task_id) {
      emailModal.resultRows = [{ ok: false, text: "发送失败：服务端没有返回任务号" }];
      return;
    }
    // 一封要等一个 min_interval（默认 60 秒），10 封就 10 分钟
    await pollEmailTask(r.task_id, Math.max(5, jobsToSend.length + 2));
  } catch (e) {
    emailModal.resultRows = [{ ok: false, text: `发送失败：${errText(e)}` }];
  } finally {
    emailBusy.value = false;
    void loadPlatformData();
  }
}

// ── 快捷键（老页面口径；只在本页可见时生效）─────────────────────────────
function onKeydown(e: KeyboardEvent) {
  if (activePage.value !== "review") return;

  const target = e.target as HTMLElement | null;
  if (
    target &&
    (["INPUT", "SELECT", "TEXTAREA"].includes(target.tagName) ||
      target.isContentEditable)
  ) {
    if (e.key === "Escape") target.blur();
    return;
  }

  if (emailModal.open) {
    if (e.key === "Escape") closeEmailPreview();
    return;
  }

  const k = e.key.toLowerCase();
  if (e.key === "ArrowDown" || k === "j") {
    e.preventDefault();
    if (idx.value < list.value.length - 1) idx.value++;
  } else if (e.key === "ArrowUp" || k === "k") {
    e.preventDefault();
    if (idx.value > 0) idx.value--;
  } else if (k === "a") {
    e.preventDefault();
    void setStatus("applied");
  } else if (k === "s") {
    e.preventDefault();
    void setStatus("skipped");
  } else if (k === "l") {
    e.preventDefault();
    void setStatus("shortlisted");
  } else if (k === "g") {
    e.preventDefault();
    void greet();
  } else if (e.key === "Enter") {
    e.preventDefault();
    void focusJob();
  }
}

onMounted(() => {
  void checkEmailReady();
  window.addEventListener("keydown", onKeydown);
});

onBeforeUnmount(() => {
  window.removeEventListener("keydown", onKeydown);
  if (fillTimer) window.clearInterval(fillTimer);
  if (toastTimer) window.clearTimeout(toastTimer);
});

const TABS: { key: ReviewFilter; label: string }[] = [
  { key: "all", label: "全部" },
  { key: "new", label: "待看" },
  { key: "shortlisted", label: "收藏" },
  { key: "applied", label: "已投" },
  { key: "skipped", label: "跳过" },
];
</script>

<template>
  <div id="review-page" class="h-full w-full p-4 min-h-0 flex flex-col gap-3">
    <!-- 顶部：统计 + 平台/文件 + 筛选 + 动作 -->
    <div class="card px-4 py-3 shrink-0 flex flex-col gap-3">
      <div class="flex flex-wrap items-center gap-x-4 gap-y-2">
        <h2 class="text-sm font-semibold text-fg shrink-0">岗位复核队列</h2>
        <div class="stats">
          <span>共 <b>{{ stats.total }}</b></span>
          <span>有邮箱 <b>{{ stats.mailable }}</b></span>
          <span>待看 <b>{{ stats.new }}</b></span>
          <span>收藏 <b>{{ stats.shortlisted }}</b></span>
          <span>已投 <b>{{ stats.applied }}</b></span>
          <span>跳过 <b>{{ stats.skipped }}</b></span>
        </div>

        <div class="flex-1"></div>

        <div class="w-36">
          <GlassSelect
            :model-value="platform"
            :options="platformOptions"
            placeholder="选择平台"
            @update:model-value="onPlatformSelect"
          />
        </div>
        <div v-if="files.length" class="w-56">
          <GlassSelect
            :model-value="file || ''"
            :options="fileOptions"
            placeholder="选择采集文件"
            @update:model-value="loadFile"
          />
        </div>
        <button
          type="button"
          class="mail-chip"
          :class="{ 'is-on': onlyMail }"
          title="只显示正文里留了邮箱的笔记（能一键发送的那批）"
          @click="toggleOnlyMail"
        >只看有邮箱</button>
        <button
          type="button"
          class="btn-ghost !py-1.5 text-xs"
          title="预览邮件草稿（只读示例）"
          @click="openEmailPreview"
        >邮件预览</button>
      </div>

      <div class="flex flex-wrap items-center gap-2">
        <input
          v-model="q"
          class="input !w-48 !py-1.5 text-xs"
          placeholder="搜岗位/公司/JD"
        />
        <input
          :value="smin ?? ''"
          type="number"
          class="input !w-24 !py-1.5 text-xs"
          placeholder="薪资≥K"
          @input="onSminInput"
        />
        <input
          v-model="excl"
          class="input !w-28 !py-1.5 text-xs"
          placeholder="排除词"
        />

        <div class="flex gap-1">
          <button
            v-for="t in TABS"
            :key="t.key"
            type="button"
            class="tab"
            :class="{ on: filter === t.key }"
            @click="filter = t.key"
          >{{ t.label }}</button>
        </div>

        <div class="flex-1"></div>

        <button
          type="button"
          class="btn-ghost !py-1.5 text-xs"
          title="按简历给这批岗位打分并生成招呼语"
          :disabled="aiBusy"
          @click="aiScreen"
        >AI 筛选</button>

        <button
          v-if="channel !== 'email'"
          type="button"
          class="btn-ghost !py-1.5 text-xs"
          title="逐条点沟通并把招呼语填进输入框（不发送）"
          :disabled="aiBusy"
          @click="aiFill"
        >{{ fillLabel }}</button>

        <button
          v-else
          type="button"
          class="btn-ghost !py-1.5 text-xs mail-send"
          :class="{ 'has-pending': pendingCount > 0 }"
          :title="sendAllTitle"
          :disabled="sendAllDisabled"
          @click="sendAllEmails"
        >{{ sendAllLabel }}</button>
      </div>
    </div>

    <!-- 列表 + 详情 -->
    <div class="card flex-1 min-h-0 grid grid-cols-[380px_1fr] overflow-hidden">
      <ReviewList
        class="border-r border-bg-border min-h-0"
        :jobs="list"
        :selected-index="idx"
        :tracking="tracking"
        :ai-items="aiItems"
        :empty-text="emptyListText"
        @select="selectJob"
      />
      <ReviewDetail
        class="overflow-y-auto p-6 min-h-0"
        :job="currentJob"
        :status="currentJob ? statusOf(currentJob, tracking) : 'new'"
        :ai="currentAi"
        :channel="channel"
        @set-status="setStatus"
        @focus="focusJob"
        @greet="greet"
        @save-greeting="saveGreeting"
      />
    </div>

    <!-- toast -->
    <Transition name="toast">
      <div v-if="toast.visible" class="toast" :class="toast.kind">{{ toast.msg }}</div>
    </Transition>

    <!-- 邮件预览 / 批量发送弹窗 -->
    <Teleport to="body">
      <div
        v-if="emailModal.open"
        class="email-overlay"
        @click.self="closeEmailPreview"
      >
        <div class="email-modal" role="dialog" aria-modal="true">
          <div class="email-modal-head">
            <h3>
              {{ emailModal.title }}
              <span v-if="emailModal.sample" class="email-badge">示例数据</span>
            </h3>
            <button
              type="button"
              class="btn-ghost !py-1.5 text-xs"
              title="关闭预览"
              @click="closeEmailPreview"
            >关闭</button>
          </div>

          <div class="email-modal-body">
            <template v-if="emailModal.mode === 'batch'">
              <div class="empty">{{ emailModal.bodyText }}</div>
            </template>
            <div v-else-if="emailModal.loading" class="empty">加载中…</div>
            <div v-else-if="emailModal.errorText" class="email-row">
              <div class="k">{{ emailModal.errorLabel }}</div>
              <div class="v danger">{{ emailModal.errorText }}</div>
            </div>
            <template v-else-if="preview">
              <div class="email-row">
                <div class="k">收件人</div>
                <div class="v" :class="{ danger: preview.toMissing }">
                  <template v-if="preview.toMissing">无（这篇笔记没有邮箱）</template>
                  <template v-else>{{ preview.to }}</template>
                </div>
              </div>
              <div class="email-row">
                <div class="k">主题</div>
                <div class="v">{{ preview.subject }}</div>
              </div>
              <div class="email-row">
                <div class="k">正文</div>
                <div class="v">{{ preview.body }}</div>
              </div>
              <div class="email-row">
                <div class="k">附件</div>
                <div class="v">{{ preview.attachments }}</div>
              </div>
              <div class="email-row">
                <div class="k">链接</div>
                <div class="v">
                  GitHub：{{ preview.github }}<br />作品演示：{{ preview.video }}
                </div>
              </div>
              <div v-if="preview.warnings.length" class="email-row">
                <div class="k">提示</div>
                <div class="v">
                  <div v-for="(w, i) in preview.warnings" :key="'w-' + i">· {{ w }}</div>
                </div>
              </div>
            </template>
            <div v-else class="empty">加载中…</div>
          </div>

          <div
            v-if="emailModal.resultTitle || emailModal.resultRows.length || emailModal.mailboxSent"
            class="email-result"
          >
            <div v-if="emailModal.resultTitle" class="result-line">
              {{ emailModal.resultTitle }}
            </div>
            <div
              v-for="(row, i) in emailModal.resultRows"
              :key="'res-' + i"
              class="result-line"
              :class="row.ok ? 'result-ok' : 'result-bad'"
            >
              {{ row.ok ? "✓ 已发送" : "✗ " + row.text }}
            </div>
            <a
              v-if="emailModal.mailboxSent > 0"
              :href="MAILBOX_URL"
              target="_blank"
              rel="noopener"
              class="btn-ghost !py-1.5 text-xs inline-flex"
            >打开邮箱查看（{{ emailModal.mailboxSent }} 封已发）</a>
          </div>

          <div class="email-modal-foot">
            <button
              type="button"
              class="btn-ghost !py-1.5 text-xs"
              :disabled="sendState.disabled"
              title="发送前会确认收件人、主题和附件"
              @click="sendEmail"
            >{{ sendState.label }}</button>
            <span class="hint">{{ sendState.hint }}</span>
          </div>
        </div>
      </div>
    </Teleport>
  </div>
</template>

<style scoped>
.stats {
  color: var(--fg-subtle);
  font-size: 12px;
  display: flex;
  gap: 12px;
  flex-wrap: wrap;
}
.stats b {
  color: var(--fg);
  font-weight: 600;
}
.mail-chip {
  font-size: 12px;
  padding: 4px 10px;
  border-radius: var(--radius-pill);
  border: 1px solid var(--glass-border);
  background: var(--glass-bg);
  color: var(--fg-muted);
  cursor: pointer;
  transition: all 0.15s ease;
  white-space: nowrap;
}
.mail-chip:hover {
  border-color: var(--glass-border-hover);
  color: var(--fg);
}
.mail-chip.is-on {
  border-color: rgba(47, 158, 99, 0.5);
  color: var(--success);
  background: rgba(47, 158, 99, 0.1);
}
.mail-send.has-pending {
  color: var(--success);
  border-color: rgba(47, 158, 99, 0.45);
}
.tab {
  padding: 4px 10px;
  border-radius: 6px;
  cursor: pointer;
  color: var(--fg-subtle);
  font-size: 12px;
  user-select: none;
  background: transparent;
  border: 1px solid transparent;
  transition: background 0.12s ease, color 0.12s ease;
}
.tab:hover {
  background: var(--glass-bg-hover);
  color: var(--fg);
}
.tab.on {
  background: var(--accent);
  color: var(--accent-fg);
}
.toast {
  position: fixed;
  right: 18px;
  bottom: 18px;
  z-index: 60;
  background: var(--bg-panel);
  border: 1px solid var(--glass-border);
  border-radius: 8px;
  padding: 10px 16px;
  font-size: 13px;
  box-shadow: var(--glass-shadow);
  max-width: 420px;
  pointer-events: none;
}
.toast.ok {
  border-color: rgba(47, 158, 99, 0.5);
  color: var(--success);
}
.toast.err {
  border-color: rgba(229, 72, 77, 0.5);
  color: var(--danger);
}
.toast-enter-active,
.toast-leave-active {
  transition: opacity 0.2s ease;
}
.toast-enter-from,
.toast-leave-to {
  opacity: 0;
}

/* 邮件弹窗 */
.email-overlay {
  position: fixed;
  inset: 0;
  z-index: 50;
  background: rgba(0, 0, 0, 0.55);
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 20px;
}
.email-modal {
  background: var(--bg-panel);
  border: 1px solid var(--glass-border);
  border-radius: 10px;
  width: min(760px, 100%);
  max-height: 88vh;
  display: flex;
  flex-direction: column;
  box-shadow: 0 12px 40px rgba(0, 0, 0, 0.5);
}
.email-modal-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  padding: 12px 16px;
  border-bottom: 1px solid var(--bg-border);
}
.email-modal-head h3 {
  margin: 0;
  font-size: 15px;
  color: var(--fg);
}
.email-badge {
  font-size: 11px;
  color: var(--warning);
  border: 1px solid var(--warning);
  border-radius: 4px;
  padding: 1px 6px;
  margin-left: 8px;
}
.email-modal-body {
  padding: 14px 16px;
  overflow-y: auto;
}
.empty {
  padding: 40px 20px;
  color: var(--fg-subtle);
  text-align: center;
  font-size: 13px;
}
.email-row {
  margin-bottom: 12px;
}
.email-row .k {
  font-size: 12px;
  color: var(--fg-subtle);
  letter-spacing: 0.5px;
  margin-bottom: 4px;
}
.email-row .v {
  white-space: pre-wrap;
  word-break: break-word;
  color: var(--fg-muted);
  font-size: 13px;
  line-height: 1.65;
}
.email-row .v.danger,
.danger {
  color: var(--danger);
}
.email-result {
  padding: 0 16px;
}
.email-result:empty {
  display: none;
}
.result-line {
  padding: 6px 0;
  font-size: 13px;
  color: var(--fg-muted);
}
.result-ok {
  color: var(--success);
}
.result-bad {
  color: var(--danger);
}
.email-result a {
  margin: 4px 0 10px;
}
.email-modal-foot {
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 12px 16px;
  border-top: 1px solid var(--bg-border);
}
.hint {
  color: var(--fg-subtle);
  font-size: 12px;
}
</style>
