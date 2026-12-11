<script setup lang="ts">
/**
 * 操作页（ADR-0018）：运行配置 + 开始助手 + 实时日志，三合一。
 *
 * 配置 → 启动 → 看日志是一条连续动作，所以不拆页。左侧配置面板可拖拽调宽、
 * 可折叠；右侧上方是运行控制条，下方是实时日志。
 */
import { onMounted, ref } from "vue";
import ConfigPanel from "@/components/ConfigPanel.vue";
import CollapsedConfigPanel from "@/components/CollapsedConfigPanel.vue";
import ControlBar from "@/components/ControlBar.vue";
import LogConsole from "@/components/LogConsole.vue";

const configCollapsed = ref(false);
const leftPanelWidth = ref(0);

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
  const container = document.getElementById("op-split-container");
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
  return Math.round(
    ((document.getElementById("op-split-container")?.offsetWidth ?? window.innerWidth) * pct) / 100,
  );
};

const onCollapse = () => {
  configCollapsed.value = true;
};

const onExpand = () => {
  configCollapsed.value = false;
};

onMounted(() => {
  leftPanelWidth.value = getDefaultWidthPx();
});
</script>

<template>
  <div id="op-split-container" class="flex h-full w-full p-4 gap-4 min-h-0">
    <!-- 左侧配置面板 -->
    <div
      :style="{ flex: `0 0 ${configCollapsed ? '4%' : leftPanelWidth + 'px'}` }"
      class="flex flex-col overflow-hidden min-h-0"
    >
      <ConfigPanel v-show="!configCollapsed" class="h-full" @collapse="onCollapse" />
      <CollapsedConfigPanel v-show="configCollapsed" class="h-full" @expand="onExpand" />
    </div>

    <!-- 拖拽手柄 -->
    <div
      v-if="!configCollapsed"
      class="group relative flex w-2 items-center justify-center hover:bg-brand/10 transition-colors cursor-col-resize shrink-0"
      @mousedown.prevent="onDragStart"
    >
      <div class="flex h-10 w-1 rounded-full bg-border group-hover:bg-brand/50 transition-colors" />
    </div>

    <!-- 右侧：运行控制条 + 实时日志 -->
    <div class="flex flex-1 flex-col overflow-hidden min-w-0 min-h-0 gap-4">
      <ControlBar />
      <div class="flex-1 min-h-0 flex flex-col">
        <LogConsole />
      </div>
    </div>
  </div>
</template>
