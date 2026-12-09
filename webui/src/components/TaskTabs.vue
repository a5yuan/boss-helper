<script setup lang="ts">
/**
 * 常驻平台标签栏（ADR-0013）。
 *
 * 一个平台一格，每格展开是完整视图。打开集合由 engine 管并持久化在
 * localStorage；这里只负责画状态、切标签、关标签（运行中先确认再停）。
 * 不再用 multiTask 判断是否渲染。
 */
import { computed, ref } from "vue";
import { useEngine, type TaskState } from "@/stores/engine";
import StatusDot from "@/components/StatusDot.vue";
import { GlassButton, GlassDialog } from "@/ui";
import { tabProgressText, tabVisual, type TabVisual } from "@/utils/platformTabs";

const engine = useEngine();

const activePlatform = computed(() => engine.params.site);

interface TabView {
  platform: string;
  label: string;
  task: TaskState | null;
  visual: TabVisual;
  progress: string;
}

const tabs = computed<TabView[]>(() =>
  engine.openPlatforms.map((platform) => {
    const task = engine.taskFor(platform);
    return {
      platform,
      label: engine.platformLabel(platform),
      task,
      visual: tabVisual(task),
      progress: tabProgressText(task),
    };
  }),
);

/** `+` 菜单里只列还没打开的平台。 */
const openable = computed(() =>
  engine.platforms.filter((p) => !engine.openPlatforms.includes(p.name)),
);

const canClose = computed(() => engine.openPlatforms.length > 1);

const menuOpen = ref(false);

function addPlatform(platform: string) {
  menuOpen.value = false;
  engine.selectPlatform(platform);
}

function switchTo(platform: string) {
  engine.selectPlatform(platform);
}

// ── 关标签：运行中先确认，确认后先 stop 再关 ──────────────────────────
const confirmTarget = ref<TabView | null>(null);
const confirmOpen = computed({
  get: () => !!confirmTarget.value,
  set: (v: boolean) => {
    if (!v) confirmTarget.value = null;
  },
});

function requestClose(tab: TabView) {
  if (!canClose.value) return;
  if (tab.task?.running) {
    confirmTarget.value = tab;
    return;
  }
  engine.closePlatform(tab.platform);
}

async function confirmClose() {
  const tab = confirmTarget.value;
  if (!tab) return;
  confirmTarget.value = null;
  if (tab.task?.running) await engine.stop(tab.task.taskId);
  engine.closePlatform(tab.platform);
}
</script>

<template>
  <div id="task-tabs" class="flex items-center gap-1.5 pb-0.5">
    <div class="flex items-center gap-1.5 min-w-0">
      <div
        v-for="tab in tabs"
        :key="tab.platform"
        class="flex items-center min-w-0 rounded-lg border transition-colors"
        :class="tab.platform === activePlatform
          ? 'bg-bg-raised border-glass-border-hover'
          : 'bg-bg-base/40 border-bg-border'"
      >
        <button
          type="button"
          :data-platform-tab="tab.platform"
          class="flex items-center gap-2 pl-3 pr-1.5 py-1.5 text-xs min-w-0 transition-colors"
          :class="tab.platform === activePlatform
            ? 'text-fg font-medium'
            : 'text-fg-muted hover:text-fg'"
          :title="tab.task?.pendingAction?.reason || tab.label"
          @click="switchTo(tab.platform)"
        >
          <StatusDot :visual="tab.visual" />
          <span class="truncate">{{ tab.label }}</span>
          <span
            class="text-[10px] shrink-0 tabular-nums"
            :class="tab.visual === 'error'
              ? 'text-[color:var(--danger)]'
              : 'text-fg-subtle'"
          >
            {{ tab.progress }}
          </span>
        </button>
        <button
          type="button"
          :data-tab-close="tab.platform"
          class="pl-0.5 pr-2 py-1.5 text-xs transition-colors"
          :class="canClose
            ? 'text-fg-subtle hover:text-fg'
            : 'text-fg-subtle/40 cursor-not-allowed'"
          :disabled="!canClose"
          :title="canClose ? '关闭标签' : '至少保留一个标签'"
          :aria-label="canClose ? `关闭 ${tab.label}` : '至少保留一个标签'"
          @click.stop="requestClose(tab)"
        >
          ×
        </button>
      </div>
    </div>

    <!-- 加一格：下拉选平台 -->
    <div class="relative shrink-0">
      <button
        type="button"
        data-add-platform
        class="w-7 h-7 rounded-lg border border-bg-border text-fg-muted hover:text-fg hover:bg-bg-raised transition-colors flex items-center justify-center text-sm leading-none"
        title="打开平台"
        aria-label="打开平台"
        :aria-expanded="menuOpen"
        @click="menuOpen = !menuOpen"
      >
        +
      </button>
      <template v-if="menuOpen">
        <div class="fixed inset-0 z-20" @click="menuOpen = false"></div>
        <div
          class="absolute left-0 top-full mt-1.5 z-30 min-w-[10rem] card !rounded-xl p-1"
          role="menu"
        >
          <button
            v-for="p in openable"
            :key="p.name"
            type="button"
            :data-open-platform="p.name"
            role="menuitem"
            class="w-full text-left px-3 py-1.5 rounded-md text-xs text-fg-muted hover:text-fg hover:bg-bg-raised transition-colors"
            @click="addPlatform(p.name)"
          >
            {{ p.display_name || p.name }}
          </button>
          <div
            v-if="!openable.length"
            class="px-3 py-2 text-[11px] text-fg-subtle"
          >
            所有平台都已打开
          </div>
        </div>
      </template>
    </div>

    <div class="flex-1 min-w-0"></div>
  </div>

  <!-- 关运行中的标签：确认框（原生 confirm 在桌面端测不了，也用不了主题） -->
  <GlassDialog
    v-model="confirmOpen"
    title="关闭运行中的标签？"
    icon="⚠️"
    width="24rem"
  >
    <p>
      {{ confirmTarget?.label }} 的任务还在跑，关掉会停止。参数会保留。
    </p>
    <template #footer>
      <GlassButton variant="ghost" size="sm" @click="confirmOpen = false">
        取消
      </GlassButton>
      <GlassButton variant="danger" size="sm" @click="confirmClose">
        停止并关闭
      </GlassButton>
    </template>
  </GlassDialog>
</template>