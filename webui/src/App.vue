<script setup lang="ts">
import { computed, ref, onMounted, onBeforeUnmount } from "vue";
import { useEngine } from "@/stores/engine";
import { useTheme } from "@/ui/theme";
import { api, type AiConfig } from "@/api";
import ConfigPanel from "@/components/ConfigPanel.vue";
import CollapsedConfigPanel from "@/components/CollapsedConfigPanel.vue";
import ControlBar from "@/components/ControlBar.vue";
import TaskTabs from "@/components/TaskTabs.vue";
import LogConsole from "@/components/LogConsole.vue";
import ResultTable from "@/components/ResultTable";
import ActionDialog from "@/components/ActionDialog.vue";
import OnboardingTour from "@/components/OnboardingTour.vue";
import SettingsDialog from "@/components/SettingsDialog.vue";
import FirstRunWizard from "@/components/FirstRunWizard.vue";
import AiConfigBar from "@/components/AiConfigBar.vue";
import ConfigErrorBar from "@/components/ConfigErrorBar.vue";
import RiskNotice from "@/components/RiskNotice.vue";
import UpdateNotice from "@/components/UpdateNotice.vue";
import yunsunIcon from "@/assets/yunsun-icon.png";

const engine = useEngine();

// 标题跟着平台变：切到小红书就不该还写着「BOSS 直聘助手」
const currentPlatformName = computed(() => {
  const p = engine.platforms.find((x) => x.name === engine.params.site);
  return p?.display_name || "";
});
const { mode, toggle } = useTheme();
const tab = ref<"logs" | "results">("logs");
const showTour = ref(false);
// 设置弹窗由顶栏齿轮 / ControlBar 打开；状态放这里，弹窗自己是纯受控的
const showSettings = ref(false);
// 打开设置时停在哪一组：首次向导的「去配置/去添加」要直达
const settingsTab = ref<"model" | "resume" | "prompt">("model");
// 首次向导：只在没走完过、且环境确实缺东西时出现（见 onMounted）
const showWizard = ref(false);

function openSettingsAt(tab: "model" | "resume" | "prompt" = "model") {
  settingsTab.value = tab;
  showSettings.value = true;
}

/** 向导走完（或跳过）：写完成标记，随后接原有的界面导览 */
function onWizardDone() {
  localStorage.setItem("boss-helper:onboarding-completed", "true");
  engine.params.onboarding_completed = true;
  showTour.value = true;
}

// 生效中的 AI 凭据来源。null = 还没读到（或后端是老版本没这个端点），此时不提示
const aiSource = ref<AiConfig["source"] | null>(null);
// 手动关掉提示条只当次有效：不写 localStorage，下次启动还想提醒
const aiNoticeDismissed = ref(false);

// config.yaml 解析失败：拿不到配置时后端会给原因，直接摆到界面上
const configErrorDismissed = ref(false);
const configError = computed(() =>
  configErrorDismissed.value ? null : engine.config?.config_error || null,
);

const showAiNotice = computed(
  () => aiSource.value === "none" && !aiNoticeDismissed.value
);

async function refreshAiSource() {
  try {
    aiSource.value = (await api.getAiConfig()).source;
  } catch {
    // 读不到就闭嘴：提示条不该因为一次网络抖动就跳出来
    aiSource.value = null;
  }
}

function onKeydown(e: KeyboardEvent) {
  if (e.key === "Escape" && showSettings.value) {
    e.stopPropagation();
    showSettings.value = false;
  }
}

// 投递统计是独立页（跟 /review 一样由 FastAPI 直接吐 HTML），新开标签过去
function openStats() {
  window.open("/stats", "_blank", "noopener");
}

// 是否折叠配置面板
const configCollapsed = ref(false);

// 左侧面板宽度（像素），由展开时的默认比例初始化
const leftPanelWidth = ref(0);

// 拖拽状态（模块级 ref，避免闭包问题）
let isDragging = false;
let dragStartX = 0;
let dragStartWidth = 0;

const onDragStart = (e: MouseEvent) => {
  isDragging = true;
  dragStartX = e.clientX;
  dragStartWidth = leftPanelWidth.value;
  document.addEventListener("mousemove", onDragMove);
  document.addEventListener("mouseup", onDragEnd);
};

const onDragMove = (e: MouseEvent) => {
  if (!isDragging) return;
  const container = document.getElementById("main-split-container");
  if (!container) return;
  const containerWidth = container.offsetWidth;
  const delta = e.clientX - dragStartX;
  const newWidth = dragStartWidth + delta;
  const minPx = Math.round(containerWidth * 0.10);
  const maxPx = Math.round(containerWidth * 0.50);
  leftPanelWidth.value = Math.max(minPx, Math.min(maxPx, newWidth));
};

const onDragEnd = () => {
  isDragging = false;
  document.removeEventListener("mousemove", onDragMove);
  document.removeEventListener("mouseup", onDragEnd);
};

const getDefaultWidthPx = () => {
  const w = window.innerWidth;
  const pct = w < 1024 ? 38 : w < 1280 ? 32 : 28;
  return Math.round((window.document.getElementById("main-split-container")?.offsetWidth ?? window.innerWidth) * pct / 100);
};

const onCollapse = () => {
  configCollapsed.value = true;
};

const onExpand = () => {
  configCollapsed.value = false;
};

onMounted(async () => {
  await engine.loadConfig();
  await engine.loadPlatforms();
  engine.connectWs();
  void refreshAiSource();
  leftPanelWidth.value = getDefaultWidthPx();
  
  // 首次启动：先检查「能不能开始」（浏览器/简历/模型），再讲界面怎么用。
  // 环境齐全的老用户直接进导览，不重复打扰。
  const completed = localStorage.getItem("boss-helper:onboarding-completed");
  if (completed !== "true" && !engine.params.onboarding_completed) {
    showWizard.value = true;
  }
  window.addEventListener("keydown", onKeydown);
});

onBeforeUnmount(() => {
  window.removeEventListener("keydown", onKeydown);
});
</script>

<template>
  <div class="h-screen flex flex-col">
    <header v-if="!engine.isFullscreen" class="flex items-center gap-3 px-6 py-3.5 border-b border-bg-border bg-bg-panel">
      <img
        :src="yunsunIcon"
        alt="云隼"
        class="w-8 h-8 rounded-xl shrink-0 select-none"
        draggable="false"
      />
      <div class="flex items-baseline gap-2 min-w-0">
        <h1 class="text-base font-semibold text-fg leading-tight shrink-0">云隼</h1>
        <span v-if="currentPlatformName" class="text-[11px] text-fg-subtle truncate">
          {{ currentPlatformName }}
        </span>
      </div>
      <div class="flex-1"></div>
      <button
        class="w-8 h-8 rounded-full border border-bg-border text-fg-muted hover:text-fg hover:bg-bg-raised transition-colors flex items-center justify-center shrink-0"
        title="使用引导"
        aria-label="使用引导"
        @click="showTour = true"
      >
        <svg
          xmlns="http://www.w3.org/2000/svg"
          width="15"
          height="15"
          viewBox="0 0 24 24"
          fill="none"
          stroke="currentColor"
          stroke-width="2.5"
          stroke-linecap="round"
          stroke-linejoin="round"
          aria-hidden="true"
        >
          <circle cx="12" cy="12" r="10" />
          <path d="M9.09 9a3 3 0 0 1 5.83 1c0 2-3 3-3 3" />
          <line x1="12" y1="17" x2="12.01" y2="17" />
        </svg>
      </button>
      <!-- 顶栏统一：胶囊（统计/主题）、26×26 方形图标（设置）、不可点的状态胶囊（连接） -->
      <button
        class="flex items-center gap-1.5 text-[12px] px-3 py-1.5 rounded-full border border-bg-border text-fg-muted hover:text-fg hover:bg-bg-raised transition-colors shrink-0"
        title="投递统计：按时间看投递量、成功率和热力图"
        @click="openStats"
      >
        <svg
          xmlns="http://www.w3.org/2000/svg"
          width="13"
          height="13"
          viewBox="0 0 24 24"
          fill="none"
          stroke="currentColor"
          stroke-width="2"
          stroke-linecap="round"
          stroke-linejoin="round"
          aria-hidden="true"
        >
          <circle cx="12" cy="12" r="9" />
          <path d="M12 7v5l3 2" />
        </svg>
        <span>投递统计</span>
      </button>
      <button
        class="w-[26px] h-[26px] rounded-md border border-bg-border text-fg-muted hover:text-fg hover:bg-bg-raised transition-colors flex items-center justify-center shrink-0"
        title="设置"
        aria-label="设置"
        @click="openSettingsAt('model')"
      >
        <svg
          xmlns="http://www.w3.org/2000/svg"
          width="14"
          height="14"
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
      <button
        class="flex items-center gap-1.5 text-[12px] px-3 py-1.5 rounded-full border border-bg-border text-fg-muted hover:text-fg hover:bg-bg-raised transition-colors shrink-0"
        :title="mode === 'light' ? '切换到深色' : '切换到浅色'"
        @click="toggle"
      >
        <svg
          v-if="mode === 'light'"
          xmlns="http://www.w3.org/2000/svg"
          width="13"
          height="13"
          viewBox="0 0 24 24"
          fill="none"
          stroke="currentColor"
          stroke-width="2"
          stroke-linecap="round"
          stroke-linejoin="round"
          aria-hidden="true"
        >
          <path d="M21 12.79A9 9 0 1 1 11.21 3 7 7 0 0 0 21 12.79z" />
        </svg>
        <svg
          v-else
          xmlns="http://www.w3.org/2000/svg"
          width="13"
          height="13"
          viewBox="0 0 24 24"
          fill="none"
          stroke="currentColor"
          stroke-width="2"
          stroke-linecap="round"
          stroke-linejoin="round"
          aria-hidden="true"
        >
          <circle cx="12" cy="12" r="4.5" />
          <path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4" />
        </svg>
        <span>{{ mode === "light" ? "深色" : "浅色" }}</span>
      </button>
      <!-- 连接状态：状态位，不可点 -->
      <span
        class="flex items-center gap-1.5 text-[11px] px-2.5 py-1 rounded-full shrink-0"
        :class="engine.wsConnected ? 'bg-emerald-500/15 text-emerald-600' : 'bg-bg-raised text-fg-subtle'"
        title="与本地后端的实时连接"
      >
        <span
          class="w-1.5 h-1.5 rounded-full shrink-0"
          :class="engine.wsConnected ? 'bg-emerald-500' : 'bg-fg-subtle'"
        ></span>
        {{ engine.wsConnected ? "已连接" : "未连接" }}
      </span>
    </header>

    <!-- 风险告知：默认收起成一行，随时可点开；不提供关闭 -->
    <RiskNotice v-if="!engine.isFullscreen" />

    <!-- config.yaml 读不出来时会静默用默认值，必须让人知道 -->
    <ConfigErrorBar
      v-if="configError && !engine.isFullscreen"
      :error="configError"
      @dismiss="configErrorDismissed = true"
    />

    <!-- 未配置 AI（三层都没有）：采集照跑，但要让人知道这次没有筛选 -->
    <AiConfigBar
      v-if="showAiNotice && !engine.isFullscreen"
      @open-settings="openSettingsAt('model')"
      @dismiss="aiNoticeDismissed = true"
    />

    <!-- 有新版本才出现；查不到 / 失败时组件自己安静地不渲染 -->
    <UpdateNotice v-if="!engine.isFullscreen" />

    <main class="flex-1 min-h-0 overflow-hidden">
      <div id="main-split-container" class="flex h-full w-full">
        <!-- 左侧配置面板 -->
        <div
          v-if="!engine.isFullscreen"
          :style="{ flex: `0 0 ${configCollapsed ? '4%' : leftPanelWidth + 'px'}` }"
          class="flex flex-col overflow-hidden pl-4 py-4"
        >
          <ConfigPanel v-show="!configCollapsed" class="h-full" @collapse="onCollapse" />
          <CollapsedConfigPanel v-show="configCollapsed" class="h-full" @expand="onExpand" />
        </div>

        <!-- 拖拽手柄（仅展开且非全屏时显示） -->
        <div
          v-if="!configCollapsed && !engine.isFullscreen"
          class="group relative flex w-2 items-center justify-center hover:bg-brand/10 transition-colors cursor-col-resize"
          @mousedown.prevent="onDragStart"
        >
          <div class="flex h-10 w-1 rounded-full bg-border group-hover:bg-brand/50 transition-colors" />
        </div>

        <!-- 右侧主内容区 -->
        <div class="flex flex-1 flex-col overflow-hidden min-w-0">
          <section
            class="flex flex-col min-w-0 overflow-hidden flex-1 min-h-0"
            :class="engine.isFullscreen ? 'p-1.5 gap-0' : 'p-4 gap-4'"
          >
            <TaskTabs v-if="!engine.isFullscreen" />
            <ControlBar v-if="!engine.isFullscreen" v-model:tab="tab" @open-settings="showSettings = true" />

            <div class="flex-1 min-h-0 flex flex-col">
              <LogConsole v-show="tab === 'logs'" />
              <ResultTable v-show="tab === 'results'" />
            </div>
          </section>
        </div>
      </div>
    </main>

    <ActionDialog />
    <!-- 保存成功后重拉来源：三层都没配 → 配上了，提示条自动消失 -->
    <FirstRunWizard
      v-model="showWizard"
      @open-settings="openSettingsAt"
      @done="onWizardDone"
    />
    <SettingsDialog
      v-model="showSettings"
      :initial-tab="settingsTab"
      @saved="refreshAiSource"
    />
    <OnboardingTour v-model="showTour" @update:tab="tab = $event" />
  </div>
</template>
