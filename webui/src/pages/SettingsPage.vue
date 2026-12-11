<script setup lang="ts">
/**
 * 设置页（ADR-0018）：模型 / 简历 / 提示词 / 邮件 四组。
 *
 * 左侧分组切换、右侧内容，内容复用 SettingsSections —— 和设置弹窗同一份逻辑。
 * 页面用 v-show 常驻（App.vue），所以进入页面时主动 reload 一次，拿到最新配置。
 */
import { ref, watch } from "vue";
import SettingsSections from "@/components/SettingsSections.vue";
import { settingsTabs, type SettingsTabKey } from "@/components/settingsTabs";
import { useNav } from "@/composables/useNav";

const { activePage } = useNav();

const activeTab = ref<SettingsTabKey>("model");
const sectionsRef = ref<InstanceType<typeof SettingsSections> | null>(null);

// 配置可能被 CLI 或另一台机器改过：每次进入设置页都重新读
watch(
  () => activePage.value,
  (page) => {
    if (page === "settings") void sectionsRef.value?.reload();
  },
  { immediate: true }
);
</script>

<template>
  <div class="h-full w-full p-4 lg:p-6 min-h-0 flex gap-4">
    <!-- 左侧分组 -->
    <aside class="w-52 shrink-0 flex flex-col gap-1 min-h-0">
      <div class="px-3 pb-3">
        <h2 class="text-base font-semibold text-fg">设置</h2>
        <p class="text-[11px] text-fg-subtle mt-1 leading-relaxed">
          四组配置各自保存，互不影响。
        </p>
      </div>

      <button
        v-for="t in settingsTabs"
        :key="t.key"
        type="button"
        class="group text-left px-3 py-2.5 rounded-xl border transition-colors"
        :class="
          activeTab === t.key
            ? 'border-brand/40 bg-brand/10'
            : 'border-transparent hover:bg-bg-raised/60'
        "
        :aria-current="activeTab === t.key ? 'page' : undefined"
        @click="activeTab = t.key"
      >
        <span
          class="block text-sm font-medium transition-colors"
          :class="activeTab === t.key ? 'text-fg' : 'text-fg-muted group-hover:text-fg'"
        >
          {{ t.label }}
        </span>
        <span class="block text-[11px] text-fg-subtle mt-0.5">{{ t.hint }}</span>
      </button>
    </aside>

    <!-- 右侧内容：滚动区在卡片上，内容限宽保证可读 -->
    <div class="flex-1 min-w-0 min-h-0 card overflow-y-auto">
      <div class="max-w-3xl px-6 py-5 lg:py-6">
        <SettingsSections ref="sectionsRef" :tab="activeTab" />
      </div>
    </div>
  </div>
</template>
