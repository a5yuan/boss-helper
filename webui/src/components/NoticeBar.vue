<!--
  横幅外壳（左侧色条 + 打底色 + 图标 + 关闭）。

  公告条和「未配置 AI」提示条共用同一套视觉：两处各写一份，改了颜色只改一处会漂移。
  内容全部走默认插槽，这里只管壳。
-->
<script setup lang="ts">
import { computed } from "vue";

type NoticeLevel = "info" | "warning" | "important";

const props = withDefaults(
  defineProps<{
    level?: NoticeLevel;
    /** 「未配置 AI」这类提示没配关闭按钮的调用方，可传 false */
    dismissible?: boolean;
  }>(),
  { level: "warning", dismissible: true }
);

const emit = defineEmits<{
  (e: "dismiss"): void;
}>();

const LEVELS = {
  info: {
    bg: "bg-blue-100 dark:bg-blue-900/40",
    border: "border-blue-500",
    icon: "🔵",
    text: "text-blue-700 dark:text-blue-300",
  },
  warning: {
    bg: "bg-yellow-100 dark:bg-yellow-900/40",
    border: "border-yellow-500",
    icon: "⚠️",
    text: "text-yellow-700 dark:text-yellow-300",
  },
  important: {
    bg: "bg-red-100 dark:bg-red-900/40",
    border: "border-red-500",
    icon: "🚨",
    text: "text-red-700 dark:text-red-300",
  },
} as const;

const cfg = computed(() => LEVELS[props.level] || LEVELS.info);
</script>

<template>
  <div
    class="notice-bar flex items-start gap-3 px-4 py-3 border-l-4 transition-all duration-300"
    :class="[cfg.bg, cfg.border]"
  >
    <span class="text-lg mt-0.5 shrink-0" aria-hidden="true">{{ cfg.icon }}</span>

    <!-- text 经插槽属性透出：颜色只有这一份定义，内容组件别自己再写一遍 -->
    <div class="flex-1 min-w-0">
      <slot :text="cfg.text" />
    </div>

    <button
      v-if="dismissible"
      type="button"
      class="shrink-0 w-6 h-6 rounded-full flex items-center justify-center text-fg-subtle hover:text-fg hover:bg-bg-raised transition-colors"
      title="关闭"
      aria-label="关闭"
      @click="emit('dismiss')"
    >
      ✕
    </button>
  </div>
</template>
