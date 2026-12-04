<!--
  首次使用向导 —— 只在新机器上出现一次。

  和 OnboardingTour 的分工：Tour 讲「界面上每块是干什么的」，
  这里只回答一个问题——「我现在能不能开始」。所以只检查三件会卡住人的事：

    1. 浏览器路径能不能用（缺了启动就报错）
    2. 有没有简历（缺了 AI 筛选没输入）
    3. 有没有配模型（缺了只能采集，不能筛选）

  每一条给出状态和「去处理」的入口，全部就绪后点「开始使用」写入完成标记。
  刻意不在这里直接编辑表单：配置项本身复杂，塞进向导只会两边都难用。
-->
<script setup lang="ts">
import { computed, ref, watch } from "vue";
import { GlassDialog, GlassButton, GlassTag } from "@/ui";
import { api, type AiConfig, type AiResumesResult } from "@/api";
import { useEngine } from "@/stores/engine";
import { computeReadiness } from "@/utils/firstRun";

const props = defineProps<{ modelValue: boolean }>();
const emit = defineEmits<{
  (e: "update:modelValue", v: boolean): void;
  /** 需要打开设置弹窗的某一组 */
  (e: "open-settings", tab: "model" | "resume"): void;
  (e: "done"): void;
}>();

const engine = useEngine();

const aiConfig = ref<AiConfig | null>(null);
const resumeCount = ref(0);
const loading = ref(true);

async function refresh() {
  loading.value = true;
  try {
    const [cfg, resumes] = await Promise.all([
      api.getAiConfig(),
      api.getAiResumes() as Promise<AiResumesResult>,
    ]);
    aiConfig.value = cfg;
    resumeCount.value = (resumes?.resumes || []).length;
  } catch {
    // 老后端没有这些接口时按「没配」处理，不要因为读不到就崩掉整页
    aiConfig.value = null;
    resumeCount.value = 0;
  } finally {
    loading.value = false;
  }
}

watch(
  () => props.modelValue,
  (open) => {
    if (open) void refresh();
  },
);

const readiness = computed(() =>
  computeReadiness({
    browserPath: engine.config?.browser_path,
    resumeCount: resumeCount.value,
    aiSource: aiConfig.value?.source,
  }),
);

const browserOk = computed(() => readiness.value.rows[0].ok);
const resumeOk = computed(() => readiness.value.rows[1].ok);
const aiOk = computed(() => readiness.value.rows[2].ok);
const readyCount = computed(() => readiness.value.readyCount);
const allReady = computed(() => readiness.value.allReady);

const rows = computed(() => [
  {
    key: "browser" as const,
    title: "浏览器",
    ok: browserOk.value,
    okText: "已找到浏览器",
    todoText: "没找到浏览器，启动会失败",
    hint: "在左侧「浏览器」一栏选择 Chrome / Edge，点「自动检测」",
    action: null,
  },
  {
    key: "resume" as const,
    title: "简历",
    ok: resumeOk.value,
    okText: resumeCount.value ? `已添加 ${resumeCount.value} 份` : "",
    todoText: "还没有简历，AI 无从判断岗位是否合适",
    hint: "点右边「去添加」，选一个 .md 文件",
    action: "resume" as const,
  },
  {
    key: "ai" as const,
    title: "AI 模型",
    ok: aiOk.value,
    okText: "已配置",
    todoText: "没配模型，只能采集、不能筛选",
    hint: "点右边「去配置」，填你自己的 API Key（不配也能用）",
    action: "model" as const,
  },
]);

function finish() {
  emit("update:modelValue", false);
  emit("done");
}

function skip() {
  emit("update:modelValue", false);
  emit("done");
}
</script>

<template>
  <GlassDialog
    :model-value="props.modelValue"
    title="开始之前"
    width="34rem"
    @update:model-value="emit('update:modelValue', $event)"
  >
    <p class="text-xs text-fg-subtle mb-4">
      检查一下这三件事。缺哪项都不影响你打开界面，但会卡住后面的步骤。
    </p>

    <p v-if="loading" class="text-xs text-fg-subtle mb-3">检查中…</p>

    <div class="space-y-3">
      <div
        v-for="row in rows"
        :key="row.key"
        class="rounded-xl border border-bg-border bg-bg-raised/40 px-4 py-3"
      >
        <div class="flex items-center gap-2">
          <span
            class="w-5 h-5 shrink-0 rounded-full flex items-center justify-center text-[11px]"
            :class="row.ok ? 'bg-emerald-500/15 text-emerald-500' : 'bg-amber-500/15 text-amber-500'"
          >
            {{ row.ok ? "✓" : "!" }}
          </span>
          <span class="text-sm font-medium text-fg">{{ row.title }}</span>
          <GlassTag v-if="row.ok" class="!text-[10px]">{{ row.okText }}</GlassTag>
          <span class="flex-1"></span>
          <GlassButton
            v-if="!row.ok && row.action"
            class="!py-1 !px-3 text-xs"
            @click="emit('open-settings', row.action)"
          >
            去{{ row.action === "resume" ? "添加" : "配置" }}
          </GlassButton>
        </div>
        <p v-if="!row.ok" class="text-[11px] text-fg-subtle mt-1.5 pl-7">
          {{ row.todoText }}<br />
          {{ row.hint }}
        </p>
      </div>
    </div>

    <template #footer>
      <div class="flex items-center w-full gap-2">
        <span class="text-[11px] text-fg-subtle mr-auto">
          {{ readyCount }} / 3 就绪
        </span>
        <GlassButton v-if="!allReady" class="!py-1.5 !px-4 text-xs" @click="skip">
          先跳过
        </GlassButton>
        <GlassButton
          class="!py-1.5 !px-4 text-xs"
          :class="allReady ? '' : 'opacity-70'"
          @click="finish"
        >
          开始使用
        </GlassButton>
      </div>
    </template>
  </GlassDialog>
</template>
