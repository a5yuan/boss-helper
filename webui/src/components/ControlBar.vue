<script setup lang="ts">
import { computed } from "vue";
import { useEngine } from "@/stores/engine";
import { useLocalStorage } from "@/composables/useLocalStorage";
import StatusDot from "@/components/StatusDot.vue";
import { tabVisual } from "@/utils/platformTabs";

defineProps<{
  tab: "logs" | "results";
}>();

const emit = defineEmits<{
  (e: "update:tab", v: "logs" | "results"): void;
  (e: "open-settings"): void;
}>();

const engine = useEngine();

const statsCollapsed = useLocalStorage<boolean>(
  "boss:stats-collapsed",
  true,
  { validator: (v): v is boolean => typeof v === "boolean" }
);

const stats = computed(() => engine.progress.stats || {});

/** 状态点：运行中蓝呼吸 / 已完成绿 / 异常红环 / 空闲灰。 */
const dotVisual = computed(() => tabVisual(engine.activeTask));

/** 异常时按钮文字跟着失败段走；没有段就明确说「重试整条」。 */
const retryLabel = computed(() => {
  const stage = engine.activeTask?.failedStage;
  if (stage === "screen") return "↻ 重试筛选";
  if (stage === "fill") return "↻ 重试填充";
  return "↻ 重试";
});
const retryHint = computed(() => {
  const stage = engine.activeTask?.failedStage;
  if (stage === "screen") return "只重跑 AI 筛选，不重新采集";
  if (stage === "fill") return "只重跑批量填充，不重新采集";
  return "后端未提供失败段，将重试整条任务";
});

const metrics = [
  { k: "success", label: "成功", cls: "text-emerald-500" },
  { k: "fail", label: "失败", cls: "text-rose-500" },
  { k: "skip", label: "跳过", cls: "text-fg-muted" },
  { k: "offline", label: "离线跳过", cls: "text-amber-500" },
  { k: "online_unknown", label: "状态未知", cls: "text-fg-subtle" },
  { k: "vue_hit", label: "Vue直读", cls: "text-fg" },
];

function openReview() {
  const w = window as any;
  if (w.pywebview?.api?.open_review) {
    w.pywebview.api.open_review();
  } else {
    window.open("/review", "_blank");
  }
}
</script>

<template>
  <div id="control-bar-main" class="card py-2.5 px-4 relative overflow-hidden">
    <div class="flex items-center gap-3 flex-wrap sm:flex-nowrap">
      <!-- 视图切换 / 复核：同一凹槽里的分段控件，选中的凸起成白块 -->
      <div
        id="tab-bar"
        class="flex gap-0.5 bg-bg-raised border border-bg-border rounded-lg p-0.5 shrink-0"
      >
        <button
          type="button"
          class="px-3 py-1 rounded-md text-xs transition-colors"
          :class="tab === 'logs' ? 'bg-bg-panel text-fg font-medium shadow-sm' : 'text-fg-muted hover:text-fg'"
          @click="emit('update:tab', 'logs')"
        >
          实时日志
        </button>
        <button
          type="button"
          class="px-3 py-1 rounded-md text-xs transition-colors"
          :class="tab === 'results' ? 'bg-bg-panel text-fg font-medium shadow-sm' : 'text-fg-muted hover:text-fg'"
          @click="emit('update:tab', 'results'); engine.loadResults()"
        >
          岗位列表
        </button>
        <!-- 复核队列是动作不是视图：放同一凹槽里，但永远不显示“选中” -->
        <button
          type="button"
          class="px-3 py-1 rounded-md text-xs transition-colors text-fg-muted hover:text-fg"
          title="在系统浏览器中打开复核队列"
          @click="openReview"
        >
          复核队列 ↗
        </button>
      </div>

      <div class="flex-1 min-w-0"></div>

      <!-- 运行状态与进度文字：状态不是视图，放右侧跟状态点并排 -->
      <div class="flex items-center gap-2 text-xs shrink-0">
        <StatusDot :visual="dotVisual" size="md" />
        <span class="font-medium text-fg-muted">
          {{ engine.statusLabel }}
          <span v-if="engine.running && engine.progress.total > 0" class="text-fg-subtle ml-1">
            已处理 {{ stats.processed || 0 }} · 成功 {{ engine.progress.done }} / {{ engine.progress.total }}
          </span>
        </span>
        <span
          v-if="engine.running && engine.seamlessMode"
          class="text-[10px] px-1.5 py-0.5 rounded bg-emerald-500/10 text-emerald-500 border border-emerald-500/20 font-medium"
        >
          无缝续接中
        </span>
        <span
          v-if="!engine.wsConnected && engine.running"
          class="text-[11px] text-amber-500"
          >· 重连中</span
        >
      </div>

      <!-- 设置（目前只装 AI 模型一组，见 ADR-0006） -->
      <button
        type="button"
        class="w-7 h-7 rounded-full flex items-center justify-center transition-fast bg-white/5 hover:bg-white/10 text-fg-muted hover:text-fg shrink-0"
        title="设置"
        aria-label="设置"
        @click="emit('open-settings')"
      >
        <svg
          xmlns="http://www.w3.org/2000/svg"
          width="15"
          height="15"
          viewBox="0 0 24 24"
          fill="none"
          stroke="currentColor"
          stroke-width="2"
          stroke-linecap="round"
          stroke-linejoin="round"
          aria-hidden="true"
        >
          <circle cx="12" cy="12" r="3" />
          <path
            d="M19.4 15a1.65 1.65 0 0 0 .33 1.82l.06.06a2 2 0 1 1-2.83 2.83l-.06-.06a1.65 1.65 0 0 0-1.82-.33 1.65 1.65 0 0 0-1 1.51V21a2 2 0 1 1-4 0v-.09a1.65 1.65 0 0 0-1.08-1.51 1.65 1.65 0 0 0-1.82.33l-.06.06a2 2 0 1 1-2.83-2.83l.06-.06a1.65 1.65 0 0 0 .33-1.82 1.65 1.65 0 0 0-1.51-1H3a2 2 0 1 1 0-4h.09a1.65 1.65 0 0 0 1.51-1.08 1.65 1.65 0 0 0-.33-1.82l-.06-.06a2 2 0 1 1 2.83-2.83l.06.06a1.65 1.65 0 0 0 1.82.33H9a1.65 1.65 0 0 0 1-1.51V3a2 2 0 1 1 4 0v.09a1.65 1.65 0 0 0 1 1.51 1.65 1.65 0 0 0 1.82-.33l.06-.06a2 2 0 1 1 2.83 2.83l-.06.06a1.65 1.65 0 0 0-.33 1.82V9a1.65 1.65 0 0 0 1.51 1H21a2 2 0 1 1 0 4h-.09a1.65 1.65 0 0 0-1.51 1z"
          />
        </svg>
      </button>

      <!-- 展开统计按钮 -->
      <button
        type="button"
        class="w-7 h-7 rounded-full flex items-center justify-center transition-fast bg-white/5 hover:bg-white/10 text-fg-muted hover:text-fg"
        :title="statsCollapsed ? '展开统计' : '折叠统计'"
        :aria-label="statsCollapsed ? '展开统计' : '折叠统计'"
        :aria-expanded="!statsCollapsed"
        @click="statsCollapsed = !statsCollapsed"
      >
        <svg
          xmlns="http://www.w3.org/2000/svg"
          width="16"
          height="16"
          viewBox="0 0 24 24"
          fill="none"
          stroke="currentColor"
          stroke-width="2"
          stroke-linecap="round"
          stroke-linejoin="round"
          aria-hidden="true"
          class="transition-transform duration-200"
          :class="statsCollapsed ? 'rotate-180' : ''"
        >
          <path d="m6 9 6 6 6-6" />
        </svg>
      </button>

      <!-- 异常重试：只重跑失败段，采集产物一条不动（ADR-0013 决策 6） -->
      <button
        v-if="engine.state === 'error'"
        type="button"
        data-retry
        class="btn-danger !py-1 !px-2.5 text-xs shrink-0"
        :title="retryHint"
        @click="engine.retryStage()"
      >
        {{ retryLabel }}
      </button>

      <!-- 采集操作按钮 -->
      <!-- 暂停 / 继续（仅运行中可见） -->
      <template v-if="engine.running && engine.state !== 'paused'">
        <button
          v-if="engine.pausing"
          class="btn-ghost !py-1 !px-2.5 text-xs opacity-60 cursor-not-allowed"
          disabled
        >
          暂停中…
        </button>
        <button
          v-else
          class="btn-ghost !py-1 !px-2.5 text-xs"
          :disabled="!engine.running"
          title="暂停采集，可稍后继续"
          @click="engine.pause(engine.activeTask?.taskId)"
        >
          ⏸ 暂停
        </button>
      </template>

      <!-- 继续（暂停时可见） -->
      <button
        v-if="engine.state === 'paused'"
        class="btn-primary !py-1 !px-2.5 text-xs"
        title="继续采集"
        @click="engine.resume(engine.activeTask?.taskId)"
      >
        ▶ 继续
      </button>

      <!-- 停止（运行中或暂停时可见） -->
      <button
        v-if="engine.running || engine.state === 'paused'"
        class="btn-danger !py-1 !px-2.5 text-xs"
        :disabled="engine.stopping"
        :class="{ 'opacity-60 cursor-not-allowed': engine.stopping }"
        @click="engine.stop(engine.activeTask?.taskId)"
      >
        {{ engine.stopping ? '■ 停止中…' : '■ 停止' }}
      </button>

      <!-- 启动（仅空闲时可见） -->
      <button
        id="start-btn"
        v-if="!engine.running && engine.state !== 'paused'"
        class="btn-primary !py-1 !px-2.5 text-xs"
        :disabled="!engine.canStart"
        :title="
          engine.params.keyword_search && !engine.params.query?.trim()
            ? '请先输入搜索关键词'
            : ''
        "
        @click="engine.start()"
      >
        ▶ 启动助手
      </button>
    </div>

    <!-- Slim 贴底极简进度条 -->
    <div v-if="engine.running" class="absolute bottom-0 left-0 right-0 h-[2px] bg-bg-raised/40 overflow-hidden">
      <div
        class="h-full bg-brand rounded-full transition-all duration-500"
        :style="{ width: engine.percent + '%' }"
      ></div>
    </div>

    <!-- 统计区：可折叠 -->
    <div
      class="grid transition-all duration-300 ease-out"
      :class="statsCollapsed
        ? 'grid-rows-[0fr] opacity-0 mt-0'
        : 'grid-rows-[1fr] opacity-100 mt-3'"
    >
      <div class="overflow-hidden">
        <div class="grid grid-cols-3 sm:grid-cols-6 gap-2 mt-3 pt-3 border-t border-bg-border/40">
          <div v-for="m in metrics" :key="m.k" class="tile px-3 py-1.5 text-center">
            <div class="text-base font-semibold" :class="m.cls">{{ stats[m.k] || 0 }}</div>
            <div class="text-[10px] text-fg-subtle">{{ m.label }}</div>
          </div>
        </div>
        <p v-if="engine.errorMsg" class="mt-2.5 text-xs text-rose-500">{{ engine.errorMsg }}</p>
      </div>
    </div>
  </div>
</template>
