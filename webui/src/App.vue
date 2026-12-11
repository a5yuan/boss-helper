<script setup lang="ts">
import { computed, ref, onMounted, onBeforeUnmount } from "vue";
import { useEngine } from "@/stores/engine";
import { useTheme } from "@/ui/theme";
import { api, type AiConfig } from "@/api";
import { useNav } from "@/composables/useNav";
import NavRail from "@/components/NavRail.vue";
import OperationPage from "@/pages/OperationPage.vue";
import JobsPage from "@/pages/JobsPage.vue";
import ReviewPage from "@/pages/ReviewPage.vue";
import StatsPage from "@/pages/StatsPage.vue";
import SettingsPage from "@/pages/SettingsPage.vue";
import TaskTabs from "@/components/TaskTabs.vue";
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
const { activePage, setPage } = useNav();

// 标题跟着平台变：切到小红书就不该还写着「BOSS 直聘助手」
const currentPlatformName = computed(() => {
  const p = engine.platforms.find((x) => x.name === engine.params.site);
  return p?.display_name || "";
});
const { mode, toggle } = useTheme();
const showTour = ref(false);
// 设置弹窗：首次向导 / AI 提示条的「去配置」仍走弹窗；导航里的「设置」是整页
const showSettings = ref(false);
const settingsTab = ref<"model" | "resume" | "prompt">("model");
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

/** 导览里「去岗位列表」这类跳转：把旧 tab 事件映射到新页面（ADR-0018） */
function onTourTab(t: "logs" | "results") {
  setPage(t === "results" ? "jobs" : "operation");
}

onMounted(async () => {
  await engine.loadConfig();
  await engine.loadPlatforms();
  engine.connectWs();
  void refreshAiSource();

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
    <header
      v-if="!engine.isFullscreen"
      class="flex items-center gap-3 px-6 py-3.5 border-b border-bg-border bg-bg-panel shrink-0"
    >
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

    <main class="flex-1 min-h-0 overflow-hidden flex">
      <!-- 左侧悬浮导航栏（ADR-0018） -->
      <NavRail v-if="!engine.isFullscreen" />

      <!-- 内容区：平台标签 + 当前页 -->
      <div class="flex-1 flex flex-col min-w-0 overflow-hidden">
        <div v-if="!engine.isFullscreen && activePage !== 'settings'" class="px-4 pt-3 shrink-0">
          <TaskTabs />
        </div>
        <div class="flex-1 min-h-0 overflow-hidden">
          <!-- 用 v-show 保活：日志/结果/配置状态切页不丢，导览也能定位到元素 -->
          <OperationPage v-show="activePage === 'operation'" />
          <JobsPage v-show="activePage === 'jobs'" />
          <ReviewPage v-show="activePage === 'review'" />
          <StatsPage v-show="activePage === 'stats'" />
          <SettingsPage v-show="activePage === 'settings'" />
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
    <OnboardingTour v-model="showTour" @update:tab="onTourTab" />
  </div>
</template>
