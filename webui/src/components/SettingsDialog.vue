<!--
  设置弹窗 —— 三块，每块**自己存自己**（互不影响，见 ADR-0007）：

  1. AI 模型：六行字段严格按 ADR-0006，逻辑与之前一致；
  2. 简历：路径引用的简历库（标签 / 只读路径 / 关键词 / 默认单选 / 删除）；
  3. 提示词：系统提示词与用户模板两段，可改可恢复默认。

  刻意没有的东西（点了也没反应的控件比没有更糟，见 ADR-0006「砍掉的」）：
  协议 tab、检测协议、多模型、名称、图标 / 高级 / 更多端点。
  取消 / 保存不再放页脚：三块各有自己的保存按钮，页脚只留「关闭」，
  免得到底部的「保存」被当成「全都存」。
-->
<script setup lang="ts">
import { computed, nextTick, ref, watch } from "vue";
import { GlassDialog, GlassSelect, GlassCheckbox, GlassTag } from "@/ui";
import EmailSettingsPanel from "@/components/EmailSettingsPanel.vue";
import { resumeApi } from "@/api";
import {
  api,
  AiValidationError,
  type AiConfig,
  type AiConfigPayload,
  type AiPromptPart,
  type AiPromptsSnapshot,
  type AiResumesResult,
  type AiTestErrorType,
} from "@/api";
import {
  detectProvider,
  isCustomProvider,
  normalizeBaseUrl,
  providerOptions,
  resolveBaseUrl,
} from "@/utils/aiProviders";
import {
  buildPromptsPayload,
  buildResumesPayload,
  canSaveResumes,
  defaultIndexAfterRemove,
  defaultLabelForPath,
  ellipsisMiddle,
  formatKeywords,
  type ResumeDraftRow,
} from "@/utils/aiContentConfig";

const props = defineProps<{
  modelValue: boolean;
  /** 打开时停在哪一组；首次向导的「去配置」靠它直达，默认 AI 模型 */
  initialTab?: TabKey;
}>();
const emit = defineEmits<{
  (e: "update:modelValue", v: boolean): void;
  /** 保存成功（PUT 成功即算，不论弹窗是否关掉）。App 据此重拉 AI 来源，提示条自动消失 */
  (e: "saved"): void;
}>();

const providerOpts = providerOptions();

// ---- 表单状态 ----
// 三块内容都塞进一个滚动区时，第一节会占满可视高度，用户发现不了下面还有
// 简历和提示词（实测内容 1577px、视口 500px）。改成分组切换。
type TabKey = "model" | "resume" | "prompt" | "email";
const activeTab = ref<TabKey>("model");
const tabs: { key: TabKey; label: string }[] = [
  { key: "model", label: "AI 模型" },
  { key: "resume", label: "简历" },
  { key: "prompt", label: "提示词" },
  { key: "email", label: "邮件" },
];

const loading = ref(false);
const saving = ref(false);
const testing = ref(false);
const fetchingModels = ref(false);

// 打开时后端生效的那份配置，用来算「哪些字段真的被改了」并显示来源徽标
const loaded = ref<AiConfig | null>(null);

const provider = ref("");
const baseUrl = ref("");
const apiKey = ref("");
const model = ref("");
const showKey = ref(false);
const ackChecked = ref(false);

// 后端已确认过隐私时，复选框置灰且已勾选
const ackSaved = computed(() => !!loaded.value?.ack_privacy);
const source = computed(() => loaded.value?.source || "none");
const hasKey = computed(() => !!loaded.value?.has_key);

// ---- 结果 / 提示 ----
const loadError = ref("");
const errorMsg = ref("");
const migrateHint = ref("");
const testState = ref<"idle" | "ok" | AiTestErrorType>("idle");
const testLatency = ref(0);
const testDetail = ref("");
const modelsFailed = ref(false);
const models = ref<string[]>([]);

const keyInput = ref<HTMLInputElement | null>(null);

// 选预设服务商时地址由预设决定，只有「自定义」（或还没配）才让手改
const baseUrlLocked = computed(() => !isCustomProvider(provider.value));
const baseUrlReady = computed(() => normalizeBaseUrl(baseUrl.value) !== "");
const busy = computed(() => loading.value || saving.value);

const canSave = computed(
  () => !saving.value && (ackSaved.value || ackChecked.value)
);

const modelOptions = computed(() => models.value.map((m) => ({ label: m, value: m })));

const testText = computed(() => {
  switch (testState.value) {
    case "ok":
      return `已连通 · ${testLatency.value}ms`;
    case "auth":
      // 401/403：密钥问题，不弹全局错误
      return "密钥无效";
    case "network":
      // 连不上 / 超时
      return "连不上";
    case "config":
      return testDetail.value || "配置不完整";
    case "http":
      return testDetail.value || "测试失败";
    default:
      return "";
  }
});

const testOk = computed(() => testState.value === "ok");

// ---- 读取 ----
async function loadConfig() {
  loading.value = true;
  loadError.value = "";
  errorMsg.value = "";
  migrateHint.value = "";
  try {
    const cfg = await api.getAiConfig();
    loaded.value = cfg;
    provider.value = detectProvider(cfg.provider, cfg.base_url);
    baseUrl.value = cfg.base_url || "";
    model.value = cfg.model || "";
    apiKey.value = "";
    showKey.value = false;
    ackChecked.value = !!cfg.ack_privacy;
    testState.value = "idle";
    testLatency.value = 0;
    testDetail.value = "";
    models.value = [];
    modelsFailed.value = false;
  } catch (e) {
    // 后端不可用 / 老版本没有这个端点：说清楚，别让整页报错
    loaded.value = null;
    loadError.value = `读取配置失败：${(e as Error).message}`;
  } finally {
    loading.value = false;
  }
}

// 每次打开都重新读，弹窗关着的时候配置可能被 CLI 或另一台机器改过
watch(
  () => props.modelValue,
  (open) => {
    if (open) {
      activeTab.value = props.initialTab || "model";
      void loadConfig();
      void loadResumes();
      void loadPrompts();
    }
  },
  { immediate: true }
);

// ---- AI 模型：交互 ----
function onProviderChange(v: string) {
  provider.value = v;
  // 约定：切服务商只动 base_url，已填的 key 和 model 保持不动
  baseUrl.value = resolveBaseUrl(v, baseUrl.value);
  // 换了服务商，上一家拉的模型列表已经不适用
  models.value = [];
  modelsFailed.value = false;
  testState.value = "idle";
  testDetail.value = "";
  errorMsg.value = "";
}

function onBaseUrlInput(e: Event) {
  baseUrl.value = (e.target as HTMLInputElement).value;
  // 手改地址即「自定义」，否则改了地址却还挂着预设名，保存下来的 provider 是错的
  if (!isCustomProvider(provider.value)) provider.value = "custom";
}

function onModelInput(e: Event) {
  model.value = (e.target as HTMLInputElement).value;
}

function toggleShowKey() {
  showKey.value = !showKey.value;
}

async function fetchModels() {
  if (!baseUrlReady.value || fetchingModels.value) return;
  fetchingModels.value = true;
  modelsFailed.value = false;
  errorMsg.value = "";
  // 拉列表用的是**已保存**的 key（密钥不进 query string），刚敲进去还没保存的用不上
  try {
    const res = await api.listAiModels(normalizeBaseUrl(baseUrl.value));
    if (res.ok && res.models.length) {
      models.value = res.models;
    } else {
      models.value = [];
      modelsFailed.value = true;
    }
  } catch {
    models.value = [];
    modelsFailed.value = true;
  } finally {
    fetchingModels.value = false;
  }
}

async function testConnection() {
  if (!baseUrlReady.value || testing.value) return;
  testing.value = true;
  testState.value = "idle";
  testDetail.value = "";
  try {
    const res = await api.testAiConnection({
      base_url: normalizeBaseUrl(baseUrl.value),
      // 留空的项不给，后端用当前生效配置兜底
      api_key: apiKey.value.trim() || undefined,
      model: model.value.trim() || undefined,
    });
    if (res.ok) {
      testState.value = "ok";
      testLatency.value = res.latency_ms ?? 0;
    } else {
      testState.value = res.error_type || "http";
      testDetail.value = res.error || "";
    }
  } catch (e) {
    testState.value = "network";
    testDetail.value = (e as Error).message;
  } finally {
    testing.value = false;
  }
}

/**
 * 组装 PUT 的 body。
 *
 * 两层考虑：
 * 1. `api_key` 空 = 不修改（GET 从来不给 key，表单里 key 位置永远是空的，不能读成「用户删了」）。
 * 2. 后端凭据是「整层取一」，不是逐字段合并。所以只要这次要写的是**新建**加密层
 *    （当前生效来源不是 secrets），就必须把 provider / base_url / model 一起带上，
 *    否则加密层只有 key、没有地址，会把原来 config.yaml 里能用的那套配置盖成半截。
 */
function buildPayload(): AiConfigPayload {
  const base = loaded.value;
  const wholeLayer = !base || base.source !== "secrets";
  const nextBaseUrl = normalizeBaseUrl(baseUrl.value);
  const nextModel = model.value.trim();

  const payload: AiConfigPayload = { ack_privacy: ackChecked.value };
  const key = apiKey.value.trim();
  if (key) payload.api_key = key;
  if (wholeLayer || nextBaseUrl !== normalizeBaseUrl(base!.base_url)) {
    payload.base_url = nextBaseUrl;
  }
  if (wholeLayer || nextModel !== (base!.model || "").trim()) {
    payload.model = nextModel;
  }
  if (wholeLayer || provider.value !== (base!.provider || "")) {
    payload.provider = provider.value;
  }
  return payload;
}

async function save() {
  if (saving.value) return;
  if (!ackSaved.value && !ackChecked.value) {
    errorMsg.value = "请先确认隐私说明";
    return;
  }
  saving.value = true;
  errorMsg.value = "";
  migrateHint.value = "";
  try {
    await api.saveAiConfig(buildPayload());
    // 就地刷新来源徽标，不关弹窗——用户能立刻确认「现在是加密存储了」
    await loadConfig();
    // 外层关心的是「现在配上了没有」，跟徽标刷新的成败无关
    emit("saved");
  } catch (e) {
    // 后端的 400 原文（如「请先确认隐私说明」）原样显示
    errorMsg.value = (e as Error).message;
  } finally {
    saving.value = false;
  }
}

/** 「迁移到加密存储」= 保存一次；但界面不回显已存的 key，必须请用户补填一次。 */
async function migrateToSecrets() {
  if (!apiKey.value.trim()) {
    // 提示只挂在密钥行下方，不往底部的保存错误里再抄一遍
    migrateHint.value = "迁移需要再填一次密钥（界面不回显已存的值）";
    await nextTick();
    keyInput.value?.focus();
    return;
  }
  await save();
}

// ---- 简历库 ----

/** 界面上的一行：比 `ResumeDraftRow` 多一个稳定 key，删行时输入框不会串位。 */
interface EditableResumeRow extends ResumeDraftRow {
  key: number;
}

let rowSeq = 0;
const resumeRows = ref<EditableResumeRow[]>([]);
/** 默认简历的**行下标**（`-1` = 一条都没有）。提交时换算成标签，后端按标签路由。 */
const resumeDefaultIndex = ref(-1);

const resumesLoading = ref(false);
const resumesSaving = ref(false);
const resumesLoadError = ref("");
const resumesError = ref("");
const resumeErrors = ref<string[]>([]);
const resumesHint = ref("");
const picking = ref(false);
const pickError = ref("");

const canSaveResumeRows = computed(
  () => !resumesLoading.value && !resumesSaving.value && canSaveResumes(resumeRows.value)
);

/** 后端行 → 编辑行。`exists` 每次重新现查，所以保存成功也用这份覆盖本地。 */
function applyResumes(res: AiResumesResult) {
  const rows = res.resumes || [];
  resumeRows.value = rows.map((r) => ({
    key: ++rowSeq,
    label: r.label,
    path: r.path,
    keywordsText: formatKeywords(r.keywords),
    exists: r.exists,
  }));
  const idx = rows.findIndex((r) => r.is_default);
  resumeDefaultIndex.value = idx >= 0 ? idx : rows.length ? 0 : -1;
}

/**
 * 上传 PDF 简历：后端会复制进用户目录、抽文本，并自动加进简历库。
 * 抽不出文本（扫描件）不是失败 —— 附件能发但 AI 读不到内容，
 * 属于半坏状态，必须明确告诉用户去补一段文本。
 */
// 扫描件 PDF 抽不出文字时的兜底：按 path 记住正在编辑哪一行、草稿是什么
const editingResumeText = ref("");
const resumeTextDraft = ref("");

function beginResumeText(path: string) {
  editingResumeText.value = path;
  resumeTextDraft.value = "";
}

async function saveResumeText(path: string) {
  const text = resumeTextDraft.value.trim();
  if (!text) {
    pickError.value = "简历内容还是空的";
    return;
  }
  try {
    const res = await resumeApi.saveText(path, text);
    if (!res.ok) {
      pickError.value = res.error || "保存失败";
      return;
    }
    editingResumeText.value = "";
    resumeTextDraft.value = "";
    await loadResumes();
    resumesHint.value = `已保存，${res.chars} 字`;
  } catch (e) {
    pickError.value = (e as Error)?.message || "保存失败";
  }
}

async function uploadResumePdf() {
  pickError.value = "";
  resumesHint.value = "";
  picking.value = true;
  try {
    const res = await resumeApi.upload();
    if (res.cancelled) return;
    if (!res.ok) {
      pickError.value = res.error || "上传失败";
      return;
    }
    await loadResumes();
    if (res.needs_text) {
      pickError.value =
        `PDF 里抽不到文字（${res.chars ?? 0} 字），附件能发但 AI 读不到简历内容。请把简历内容粘贴进来。`;
    } else {
      resumesHint.value = `已上传，自动提取 ${res.chars} 字`;
    }
  } catch (e) {
    pickError.value = (e as Error)?.message || "上传失败";
  } finally {
    picking.value = false;
  }
}

async function loadResumes() {
  resumesLoading.value = true;
  resumesLoadError.value = "";
  resumesError.value = "";
  resumeErrors.value = [];
  resumesHint.value = "";
  pickError.value = "";
  try {
    applyResumes(await api.getAiResumes());
  } catch (e) {
    resumeRows.value = [];
    resumeDefaultIndex.value = -1;
    resumesLoadError.value = `读取简历库失败：${(e as Error).message}`;
  } finally {
    resumesLoading.value = false;
  }
}

/**
 * 添加简历：先弹系统文件对话框，**选到文件才建行**，取消什么都不做。
 *
 * 这个接口会阻塞到用户关掉对话框（后端最长 120 秒），所以按钮期间显示
 * 「等待选择…」，超时由 `api.pickResumeFile` 抛出明确文案。
 */
async function addResume() {
  if (picking.value || resumesSaving.value) return;
  picking.value = true;
  pickError.value = "";
  resumesHint.value = "";
  resumesError.value = "";
  resumeErrors.value = [];
  try {
    const res = await api.pickResumeFile();
    if (res.cancelled) {
      resumesHint.value = "已取消，没有添加";
      return;
    }
    if (!res.ok || !res.path) {
      pickError.value = res.error || "没拿到路径，请重试";
      return;
    }
    const path = res.path.trim();
    if (resumeRows.value.some((row) => row.path === path)) {
      resumesHint.value = "这份简历已经在列表里了";
      return;
    }
    resumeRows.value.push({
      key: ++rowSeq,
      label: defaultLabelForPath(path),
      path,
      keywordsText: "",
      exists: res.exists !== false,
    });
    // 之前一条都没有（默认是 -1）：新加的就当默认，否则保存后默认项会是空的
    if (resumeDefaultIndex.value < 0) resumeDefaultIndex.value = 0;
    resumesHint.value = "已添加，点「保存简历」生效";
  } catch (e) {
    // 超时 / 后端没起：明确说出来，别让人盯着「等待选择…」没下文
    pickError.value = (e as Error).message || "打开文件对话框失败";
  } finally {
    picking.value = false;
  }
}

/** 删一行。删掉的是默认那行时默认自动落到剩下的第一条（一条不剩则没有默认）。 */
function removeRow(index: number) {
  resumeDefaultIndex.value = defaultIndexAfterRemove(
    resumeRows.value.length,
    resumeDefaultIndex.value,
    index
  );
  resumeRows.value.splice(index, 1);
  resumesError.value = "";
  resumeErrors.value = [];
  resumesHint.value = "";
}

async function saveResumes() {
  if (!canSaveResumeRows.value) return;
  resumesError.value = "";
  resumeErrors.value = [];
  resumesHint.value = "";
  resumesSaving.value = true;
  try {
    const res = await api.saveAiResumes(
      buildResumesPayload(resumeRows.value, resumeDefaultIndex.value)
    );
    applyResumes(res);
    resumesHint.value = "已保存";
  } catch (e) {
    // 后端一次可能给多条（标签重复 / 第 N 条没填路径），逐条都列出来
    if (e instanceof AiValidationError) resumeErrors.value = e.errors;
    else resumesError.value = `保存失败：${(e as Error).message}`;
  } finally {
    resumesSaving.value = false;
  }
}

/** 只读路径按行宽省略中间：头部留盘符 / 一级目录，尾部留文件名。悬停看全文。 */
function pathLabel(path: string): string {
  return ellipsisMiddle(path, 44);
}

// ---- 提示词 ----

const promptSystem = ref("");
const promptUser = ref("");
const promptIsCustomSystem = ref(false);
const promptIsCustomUser = ref(false);
const promptDefaults = ref({ system: "", user: "" });
/** 打开 / 上次保存时的生效文本，用来算「这次改的是哪一半」 */
const promptLoaded = ref({ system: "", user: "" });

const promptsLoading = ref(false);
const promptsSaving = ref(false);
const promptsResetting = ref(false);
const promptsLoadError = ref("");
const promptErrors = ref<string[]>([]);
const promptHint = ref("");
/** 二次确认：空串 = 没在确认状态（恢复默认不可逆，不弹系统确认框） */
const confirmingReset = ref<AiPromptPart | "">("");

const promptsBusy = computed(
  () => promptsLoading.value || promptsSaving.value || promptsResetting.value
);

/** 已经自定义过，或者刚在框里改回/改坏——两种情况下「恢复默认」都有意义。 */
const systemResettable = computed(
  () => promptIsCustomSystem.value || promptSystem.value !== promptDefaults.value.system
);
const userResettable = computed(
  () => promptIsCustomUser.value || promptUser.value !== promptDefaults.value.user
);

function applyPrompts(snapshot: AiPromptsSnapshot) {
  promptSystem.value = snapshot.system;
  promptUser.value = snapshot.user;
  promptLoaded.value = { system: snapshot.system, user: snapshot.user };
  promptIsCustomSystem.value = !!snapshot.is_custom_system;
  promptIsCustomUser.value = !!snapshot.is_custom_user;
  promptDefaults.value = {
    system: snapshot.defaults?.system ?? "",
    user: snapshot.defaults?.user ?? "",
  };
}

async function fetchPrompts() {
  const snapshot = await api.getAiPrompts();
  applyPrompts(snapshot);
}

async function loadPrompts() {
  promptsLoading.value = true;
  promptsLoadError.value = "";
  promptErrors.value = [];
  promptHint.value = "";
  confirmingReset.value = "";
  try {
    await fetchPrompts();
  } catch (e) {
    promptsLoadError.value = `读取提示词失败：${(e as Error).message}`;
  } finally {
    promptsLoading.value = false;
  }
}

async function savePrompts() {
  if (promptsBusy.value) return;
  promptErrors.value = [];
  promptHint.value = "";
  confirmingReset.value = "";
  const payload = buildPromptsPayload(promptLoaded.value, {
    system: promptSystem.value,
    user: promptUser.value,
  });
  if (!Object.keys(payload).length) {
    // 没改动就不发：两半都发会把没动的那半也标成「已自定义」
    promptHint.value = "没有改动，不用保存";
    return;
  }
  promptsSaving.value = true;
  try {
    await api.saveAiPrompts(payload);
    promptHint.value = "已保存";
    // is_custom_* / 指纹以后端为准，别在本地猜
    try {
      await fetchPrompts();
    } catch {
      // 保存已经成功了，刷不到就保持当前文本
    }
  } catch (e) {
    // 缺 {resume}、缺 score 之类会一次返回好几条：全部列出来，别只显示第一条
    if (e instanceof AiValidationError) promptErrors.value = e.errors;
    else promptErrors.value = [`保存失败：${(e as Error).message}`];
  } finally {
    promptsSaving.value = false;
  }
}

function askReset(part: "system" | "user") {
  promptHint.value = "";
  promptErrors.value = [];
  confirmingReset.value = part;
}

async function doReset(part: "system" | "user") {
  if (promptsBusy.value) return;
  confirmingReset.value = "";
  promptsResetting.value = true;
  promptErrors.value = [];
  promptHint.value = "";
  try {
    await api.resetAiPrompts(part);
    // 任务书要求：reset 后重新 GET，文本框刷回默认（而不是本地塞默认常量）
    await fetchPrompts();
    promptHint.value = part === "system" ? "系统提示词已恢复默认" : "用户模板已恢复默认";
  } catch (e) {
    if (e instanceof AiValidationError) promptErrors.value = e.errors;
    else promptErrors.value = [`恢复默认失败：${(e as Error).message}`];
  } finally {
    promptsResetting.value = false;
  }
}

function close() {
  emit("update:modelValue", false);
}
</script>

<template>
  <GlassDialog
    :model-value="props.modelValue"
    title="设置"
    width="38rem"
    @update:model-value="emit('update:modelValue', $event)"
  >
    <div class="flex gap-1 mb-4">
      <button
        v-for="t in tabs"
        :key="t.key"
        type="button"
        class="px-3 py-1 rounded-md text-xs transition-colors"
        :class="
          activeTab === t.key
            ? 'bg-brand text-bg-base font-medium'
            : 'text-fg-muted hover:text-fg'
        "
        @click="activeTab = t.key"
      >
        {{ t.label }}
      </button>
    </div>

    <div class="max-h-[72vh] overflow-y-auto pr-1">
      <!-- ── 1. AI 模型 ───────────────────────────────────────────── -->
      <section v-show="activeTab === 'model'" class="space-y-4">
        <h3 class="text-sm font-semibold text-fg">AI 模型</h3>

        <p v-if="loadError" class="text-xs text-rose-500">{{ loadError }}</p>
        <p v-else-if="loading" class="text-xs text-fg-subtle">读取中…</p>

        <!-- 服务商 -->
        <div>
          <label class="field-label">服务商</label>
          <GlassSelect
            :model-value="provider"
            :options="providerOpts"
            :disabled="busy"
            placeholder="请选择服务商"
            @update:model-value="onProviderChange"
          />
        </div>

        <!-- Base URL -->
        <div>
          <label class="field-label">Base URL</label>
          <input
            :value="baseUrl"
            type="text"
            class="input"
            placeholder="https://api.example.com/v1"
            :disabled="busy || baseUrlLocked"
            @input="onBaseUrlInput"
          />
          <p class="text-[11px] text-fg-subtle mt-1">
            {{
              baseUrlLocked
                ? "由预设服务商决定；要改地址请选「自定义」"
                : "末尾不要带 /chat/completions，程序自己拼"
            }}
          </p>
        </div>

        <!-- API 密钥 -->
        <div>
          <label class="field-label">API 密钥</label>
          <div class="flex items-center gap-2">
            <input
              ref="keyInput"
              v-model="apiKey"
              :type="showKey ? 'text' : 'password'"
              class="input"
              autocomplete="off"
              :placeholder="hasKey ? '已保存，留空表示不修改' : '粘贴服务商的 API Key'"
              :disabled="busy || source === 'env'"
            />
            <button
              type="button"
              class="text-[11px] text-fg-subtle hover:text-fg transition-colors shrink-0 disabled:opacity-50"
              :disabled="source === 'env'"
              @click="toggleShowKey"
            >
              {{ showKey ? "隐藏" : "显示" }}
            </button>
          </div>

          <!-- 来源徽标：界面据此说明「这个 key 到底从哪来」 -->
          <p v-if="source === 'file'" class="text-[11px] text-amber-500 mt-1.5 flex items-center gap-2 flex-wrap">
            <span>来自 config.yaml（明文）</span>
            <button
              type="button"
              class="underline hover:text-fg transition-colors"
              :disabled="busy"
              @click="migrateToSecrets"
            >
              迁移到加密存储
            </button>
          </p>
          <p v-else-if="source === 'env'" class="text-[11px] text-amber-500 mt-1.5">
            来自环境变量，界面不可修改
          </p>
          <p v-else-if="source === 'secrets'" class="text-[11px] text-fg-subtle mt-1.5">
            已加密保存
          </p>
          <p v-if="migrateHint" class="text-[11px] text-rose-500 mt-1">{{ migrateHint }}</p>
        </div>

        <!-- 模型 -->
        <div>
          <div class="flex items-end justify-between gap-2">
            <label class="field-label !mb-0">模型</label>
            <button
              type="button"
              class="text-[11px] text-fg-subtle hover:text-fg transition-colors disabled:opacity-50"
              :disabled="!baseUrlReady || busy || fetchingModels"
              :title="baseUrlReady ? '按已保存的密钥拉取模型列表' : '请先填写 Base URL'"
              @click="fetchModels"
            >
              {{ fetchingModels ? "获取中…" : "获取模型" }}
            </button>
          </div>
          <div class="mt-1.5">
            <GlassSelect
              v-if="models.length"
              :model-value="model"
              :options="modelOptions"
              :disabled="busy"
              filterable
              placeholder="请选择模型"
              @update:model-value="model = $event"
            />
            <input
              v-else
              :value="model"
              type="text"
              class="input"
              placeholder="例如 deepseek-chat"
              :disabled="busy"
              @input="onModelInput"
            />
          </div>
          <p v-if="modelsFailed" class="text-[11px] text-fg-subtle mt-1">
            该服务商不提供模型列表，请手填
          </p>
        </div>

        <!-- 测试连接 -->
        <div>
          <div class="flex items-center gap-3">
            <button
              type="button"
              class="btn-ghost !py-1 !px-3 text-xs"
              :disabled="!baseUrlReady || testing || busy"
              :title="baseUrlReady ? '发一条 1 token 的对话探活' : '请先填写 Base URL'"
              @click="testConnection"
            >
              <span
                v-if="testing"
                class="inline-block w-3 h-3 rounded-full border-2 border-fg-subtle border-t-transparent animate-spin"
                aria-hidden="true"
              ></span>
              {{ testing ? "测试中…" : "测试连接" }}
            </button>
            <span
              v-if="testText"
              class="text-xs"
              :class="testOk ? 'text-emerald-500' : 'text-rose-500'"
              :title="testDetail"
            >
              {{ testText }}
            </span>
          </div>
        </div>

        <!-- 隐私确认 -->
        <label
          class="flex items-start gap-2 text-[11px] leading-relaxed"
          :class="ackSaved ? 'text-fg-subtle cursor-default' : 'text-fg-muted cursor-pointer'"
        >
          <GlassCheckbox
            :model-value="ackChecked"
            :disabled="ackSaved"
            @update:model-value="ackChecked = $event"
          />
          <span>筛选时会把简历摘要和岗位描述发送给你配置的模型服务商</span>
        </label>

        <p v-if="!canSave && !saving" class="text-[11px] text-rose-500">
          请先确认隐私说明
        </p>
        <p v-if="errorMsg" class="text-[11px] text-rose-500">{{ errorMsg }}</p>

        <div class="flex justify-end">
          <button
            type="button"
            class="btn-primary !py-1.5 !px-4 text-xs"
            :disabled="!canSave"
            :class="{ 'opacity-60 cursor-not-allowed': !canSave }"
            @click="save"
          >
            {{ saving ? "保存中…" : "保存" }}
          </button>
        </div>
      </section>

      <!-- ── 2. 简历 ─────────────────────────────────────────────── -->
      <section v-show="activeTab === 'resume'" class="space-y-2">
        <div class="flex items-baseline justify-between gap-2">
          <h3 class="text-sm font-semibold text-fg">简历</h3>
          <span class="text-[11px] text-fg-subtle">按关键词选参考简历；上传 PDF 会复制进用户目录并自动提取文字</span>
        </div>

        <p v-if="resumesLoadError" class="text-xs text-rose-500">{{ resumesLoadError }}</p>
        <p v-else-if="resumesLoading" class="text-xs text-fg-subtle">读取中…</p>
        <p v-else-if="!resumeRows.length" class="text-xs text-fg-subtle">
          还没有简历。传一份 PDF 最省事（会自动提取文字），也可以「添加简历」挑一个 .md 文件。
        </p>

        <div
          v-for="(row, i) in resumeRows"
          :key="row.key"
          class="rounded-xl border border-bg-border px-2.5 py-2 space-y-1.5"
        >
          <div class="flex items-center gap-2">
            <input
              v-model="row.label"
              type="text"
              class="input !py-1 !px-2 text-xs !w-36"
              placeholder="标签"
              :disabled="resumesSaving"
            />
            <label class="flex items-center gap-1 text-[11px] text-fg-subtle cursor-pointer shrink-0">
              <input
                type="radio"
                name="resume-default"
                class="accent-brand h-3 w-3 cursor-pointer"
                :checked="resumeDefaultIndex === i"
                :disabled="resumesSaving"
                @change="resumeDefaultIndex = i"
              />
              默认
            </label>
            <button
              type="button"
              class="ml-auto text-[13px] leading-none text-fg-subtle hover:text-rose-500 transition-colors disabled:opacity-40"
              :disabled="resumesSaving"
              title="删除这条"
              aria-label="删除这条"
              @click="removeRow(i)"
            >
              ✕
            </button>
          </div>

          <!-- 路径只读展示：过长中间省略，悬停看全文 -->
          <p
            class="text-[11px] font-mono break-all"
            :class="row.exists ? 'text-fg-subtle' : 'text-rose-500'"
            :title="row.path"
          >
            {{ pathLabel(row.path) }}
          </p>
          <div v-if="!row.exists" class="space-y-1.5">
            <p class="text-[11px] text-rose-500">
              AI 读不到简历内容（这份文件不存在，或上传的 PDF 没有可提取的文字）
            </p>
            <button
              v-if="editingResumeText !== row.path"
              type="button"
              class="text-[11px] text-fg-subtle hover:text-fg underline decoration-dotted"
              @click="beginResumeText(row.path)"
            >
              粘贴简历文本
            </button>
            <div v-else class="space-y-1.5">
              <textarea
                v-model="resumeTextDraft"
                rows="6"
                class="input text-xs"
                placeholder="把简历正文粘进来（AI 用它评分、写开场段）"
              ></textarea>
              <div class="flex items-center gap-2">
                <button
                  type="button"
                  class="btn-primary !py-1 !px-3 text-[11px]"
                  @click="saveResumeText(row.path)"
                >
                  保存文本
                </button>
                <button
                  type="button"
                  class="text-[11px] text-fg-subtle hover:text-fg"
                  @click="editingResumeText = ''"
                >
                  取消
                </button>
              </div>
            </div>
          </div>

          <input
            v-model="row.keywordsText"
            type="text"
            class="input !py-1 !px-2 text-xs"
            placeholder="关键词，逗号分隔（如 前端, vue）"
            :disabled="resumesSaving"
          />
        </div>

        <div class="flex items-center gap-2 flex-wrap pt-0.5">
          <button
            type="button"
            class="btn-ghost !py-1.5 !px-3 text-xs"
            :disabled="resumesLoading || resumesSaving || picking"
            :title="picking ? '系统文件对话框开着，选完或关掉它' : '选一个简历文件（只存路径）'"
            @click="addResume"
          >
            <span
              v-if="picking"
              class="inline-block w-3 h-3 rounded-full border-2 border-fg-subtle border-t-transparent animate-spin"
              aria-hidden="true"
            ></span>
            {{ picking ? "等待选择…" : "+ 添加简历" }}
          </button>
          <button
            type="button"
            class="btn-ghost !py-1.5 !px-3 text-xs"
            :disabled="resumesLoading || resumesSaving || picking"
            title="上传 PDF：自动复制进用户目录并提取文本，AI 和邮件都能用"
            @click="uploadResumePdf"
          >
            上传 PDF
          </button>
          <span v-if="resumesHint" class="text-[11px] text-fg-subtle">{{ resumesHint }}</span>
          <span v-if="pickError" class="text-[11px] text-rose-500">{{ pickError }}</span>

          <button
            type="button"
            class="btn-primary !py-1.5 !px-4 text-xs ml-auto"
            :disabled="!canSaveResumeRows"
            :class="{ 'opacity-60 cursor-not-allowed': !canSaveResumeRows }"
            @click="saveResumes"
          >
            {{ resumesSaving ? "保存中…" : "保存简历" }}
          </button>
        </div>

        <p v-if="resumesError" class="text-[11px] text-rose-500">{{ resumesError }}</p>
        <ul v-if="resumeErrors.length" class="text-[11px] text-rose-500 space-y-0.5">
          <li v-for="(msg, i) in resumeErrors" :key="i">· {{ msg }}</li>
        </ul>
      </section>

      <!-- ── 3. 提示词 ───────────────────────────────────────────── -->
      <section v-show="activeTab === 'prompt'" class="space-y-3">
        <div class="flex items-baseline justify-between gap-2">
          <h3 class="text-sm font-semibold text-fg">提示词</h3>
          <span class="text-[11px] text-fg-subtle">改动会让已筛岗位重新计算</span>
        </div>

        <p v-if="promptsLoadError" class="text-xs text-rose-500">{{ promptsLoadError }}</p>
        <p v-else-if="promptsLoading" class="text-xs text-fg-subtle">读取中…</p>

        <!-- 系统提示词 -->
        <div>
          <div class="flex items-center justify-between gap-2">
            <label class="field-label !mb-0">系统提示词</label>
            <div class="flex items-center gap-2">
              <GlassTag v-if="promptIsCustomSystem" variant="brand">已自定义</GlassTag>
              <button
                type="button"
                class="text-[11px] text-fg-subtle hover:text-fg underline transition-colors disabled:opacity-40"
                :disabled="promptsBusy || !systemResettable"
                @click="askReset('system')"
              >
                恢复默认
              </button>
            </div>
          </div>
          <textarea
            v-model="promptSystem"
            class="input mt-1.5 font-mono text-[11px] leading-relaxed resize-y"
            rows="10"
            spellcheck="false"
            :disabled="promptsBusy"
          ></textarea>
          <div
            v-if="confirmingReset === 'system'"
            class="mt-1.5 flex items-center gap-2 text-[11px] flex-wrap"
          >
            <span class="text-amber-500">恢复默认会删掉这半段的改动，不可撤销。确认？</span>
            <button
              type="button"
              class="btn-danger !py-1 !px-2 text-[11px]"
              :disabled="promptsResetting"
              @click="doReset('system')"
            >
              确认恢复
            </button>
            <button
              type="button"
              class="btn-ghost !py-1 !px-2 text-[11px]"
              @click="confirmingReset = ''"
            >
              取消
            </button>
          </div>
        </div>

        <!-- 用户模板 -->
        <div>
          <div class="flex items-center justify-between gap-2">
            <label class="field-label !mb-0">用户模板</label>
            <div class="flex items-center gap-2">
              <GlassTag v-if="promptIsCustomUser" variant="brand">已自定义</GlassTag>
              <button
                type="button"
                class="text-[11px] text-fg-subtle hover:text-fg underline transition-colors disabled:opacity-40"
                :disabled="promptsBusy || !userResettable"
                @click="askReset('user')"
              >
                恢复默认
              </button>
            </div>
          </div>
          <textarea
            v-model="promptUser"
            class="input mt-1.5 font-mono text-[11px] leading-relaxed resize-y"
            rows="18"
            spellcheck="false"
            :disabled="promptsBusy"
          ></textarea>
          <p class="text-[11px] text-fg-subtle mt-1">
            必须保留 <code>{resume}</code> 等占位符，缺一个后端会拒绝保存
          </p>
          <div
            v-if="confirmingReset === 'user'"
            class="mt-1.5 flex items-center gap-2 text-[11px] flex-wrap"
          >
            <span class="text-amber-500">恢复默认会删掉这半段的改动，不可撤销。确认？</span>
            <button
              type="button"
              class="btn-danger !py-1 !px-2 text-[11px]"
              :disabled="promptsResetting"
              @click="doReset('user')"
            >
              确认恢复
            </button>
            <button
              type="button"
              class="btn-ghost !py-1 !px-2 text-[11px]"
              @click="confirmingReset = ''"
            >
              取消
            </button>
          </div>
        </div>

        <ul v-if="promptErrors.length" class="text-[11px] text-rose-500 space-y-0.5">
          <li v-for="(msg, i) in promptErrors" :key="i">· {{ msg }}</li>
        </ul>

        <div class="flex items-center gap-2 justify-end">
          <span v-if="promptHint" class="text-[11px] text-fg-subtle">{{ promptHint }}</span>
          <button
            type="button"
            class="btn-primary !py-1.5 !px-4 text-xs"
            :disabled="promptsBusy"
            :class="{ 'opacity-60 cursor-not-allowed': promptsBusy }"
            @click="savePrompts"
          >
            {{ promptsSaving ? "保存中…" : "保存提示词" }}
          </button>
        </div>
      </section>

      <!-- 邮件：凭据 + 作品附件。两块各存各的（ADR-0010） -->
      <section v-show="activeTab === 'email'">
        <EmailSettingsPanel @saved="emit('saved')" />
      </section>
    </div>

    <template #footer>
      <button type="button" class="btn-ghost !py-1.5 !px-4 text-xs" @click="close">
        关闭
      </button>
    </template>
  </GlassDialog>
</template>
