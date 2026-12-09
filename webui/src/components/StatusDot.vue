<!--
  StatusDot — 四态状态点（ADR-0013）

  运行中：蓝 #378ADD，呼吸（1.6s opacity + scale）
  已完成：绿 var(--success)，静止
  异常：红 var(--danger)，向外扩散的红环（2s）
  空闲：灰 var(--fg-subtle)，静止
-->
<script setup lang="ts">
import type { TabVisual } from "@/utils/platformTabs";

withDefaults(
  defineProps<{
    visual?: TabVisual;
    size?: "sm" | "md";
  }>(),
  { visual: "idle", size: "sm" },
);
</script>

<template>
  <span
    class="status-dot"
    :class="[`status-dot--${visual}`, size === 'md' ? 'status-dot--md' : '']"
    aria-hidden="true"
  />
</template>

<style scoped>
.status-dot {
  position: relative;
  display: inline-block;
  width: 8px;
  height: 8px;
  border-radius: 9999px;
  background: var(--fg-subtle);
  flex: none;
}
.status-dot--md {
  width: 10px;
  height: 10px;
}
.status-dot--running {
  background: var(--status-running);
  animation: dot-breathe 1.6s ease-in-out infinite;
}
.status-dot--done {
  background: var(--success);
}
.status-dot--error {
  background: var(--danger);
}
/* 扩散环用伪元素：不占布局，也不影响点击区域 */
.status-dot--error::after {
  content: "";
  position: absolute;
  inset: 0;
  border-radius: 9999px;
  border: 1.5px solid var(--danger);
  animation: dot-ring 2s ease-out infinite;
}

@keyframes dot-breathe {
  0%,
  100% {
    opacity: 1;
    transform: scale(1);
  }
  50% {
    opacity: 0.55;
    transform: scale(0.82);
  }
}

@keyframes dot-ring {
  0% {
    transform: scale(1);
    opacity: 0.65;
  }
  100% {
    transform: scale(2.6);
    opacity: 0;
  }
}
</style>