<!--
  设置弹窗 —— 目前只有「AI 模型」一组，六行字段严格按 ADR-0006。

  刻意没有的东西（点了也没反应的控件比没有更糟，见 ADR-0006「砍掉的」）：
  协议 tab、检测协议、多模型、名称、图标 / 高级 / 更多端点，以及列表式的「添加」。
  底部只有「取消 / 保存」——这个表单描述的是唯一的那套配置，不是列表里的一项。
-->
<script setup lang="ts">
import { computed, nextTick, ref, watch } from "vue";
import { GlassDialog, GlassSelect, GlassCheckbox } from "@/ui";
import { api, type AiConfig, type AiConfigPayload, type AiTestErrorType } from "@/api";
import {
  detectProvider,
  isCustomProvider,
  normalizeBaseUrl,
  providerOptions,
  resolveBaseUrl,
} from "@/utils/aiProviders";

const props = defineProps<{ modelValue: boolean }>();
const emit = defineEmits<{
  (e: "update:modelValue", v: boolean): void;
  /** 保存成功（PUT 成功即算，不论弹窗是否关掉）。App 据此重拉 AI 来源，提示条自动消失 */
  (e: "saved"): void;
}>();

const providerOpts = providerOptions();

// ---- 表单状态 ----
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
    if (open) void loadConfig();
  },
  { immediate: true }
);

// ---- 交互 ----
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

function close() {
  emit("update:modelValue", false);
}
</script>

<template>
  <GlassDialog
    :model-value="props.modelValue"
    title="设置"
    width="34rem"
    @update:model-value="emit('update:modelValue', $event)"
  >
    <div class="space-y-4">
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
    </div>

    <template #footer>
      <button type="button" class="btn-ghost !py-1.5 !px-4 text-xs" @click="close">
        取消
      </button>
      <button
        type="button"
        class="btn-primary !py-1.5 !px-4 text-xs"
        :disabled="!canSave"
        :class="{ 'opacity-60 cursor-not-allowed': !canSave }"
        @click="save"
      >
        {{ saving ? "保存中…" : "保存" }}
      </button>
    </template>
  </GlassDialog>
</template>
