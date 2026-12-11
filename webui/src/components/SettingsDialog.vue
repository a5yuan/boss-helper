<!--
  设置弹窗（ADR-0018）。

  内容已抽到 SettingsSections，这里只负责弹窗壳：标题、横向分组 tab、滚动区、关闭。
  首次向导 FirstRunWizard / AI 提示条 AiConfigBar 的「去配置」仍走它（openSettingsAt），
  导航里的「设置」是整页 SettingsPage。
-->
<script setup lang="ts">
import { ref, watch } from "vue";
import { GlassDialog } from "@/ui";
import SettingsSections from "@/components/SettingsSections.vue";
import { settingsTabs, type SettingsTabKey } from "@/components/settingsTabs";

const props = withDefaults(
  defineProps<{
    modelValue: boolean;
    /** 打开时停在哪一组；首次向导的「去配置」靠它直达，默认 AI 模型 */
    initialTab?: SettingsTabKey;
  }>(),
  { initialTab: "model" }
);
const emit = defineEmits<{
  (e: "update:modelValue", v: boolean): void;
  /** 保存成功（PUT 成功即算，不论弹窗是否关掉）。App 据此重拉 AI 来源，提示条自动消失 */
  (e: "saved"): void;
}>();

const activeTab = ref<SettingsTabKey>("model");
const sectionsRef = ref<InstanceType<typeof SettingsSections> | null>(null);

// 每次打开都重新读，弹窗关着的时候配置可能被 CLI 或另一台机器改过
watch(
  () => props.modelValue,
  (open) => {
    if (open) {
      activeTab.value = props.initialTab || "model";
      void sectionsRef.value?.reload();
    }
  },
  { immediate: true }
);

function close() {
  emit("update:modelValue", false);
}
</script>

<template>
  <GlassDialog
    :model-value="props.modelValue"
    title="设置"
    width="38rem"
    @update:model-value="emit('update:modelValue', $event)"
  >
    <div class="flex gap-1 mb-4">
      <button
        v-for="t in settingsTabs"
        :key="t.key"
        type="button"
        class="px-3 py-1 rounded-md text-xs transition-colors"
        :class="
          activeTab === t.key
            ? 'bg-brand text-bg-base font-medium'
            : 'text-fg-muted hover:text-fg'
        "
        @click="activeTab = t.key"
      >
        {{ t.label }}
      </button>
    </div>

    <div class="max-h-[72vh] overflow-y-auto pr-1">
      <SettingsSections
        ref="sectionsRef"
        :tab="activeTab"
        @saved="emit('saved')"
      />
    </div>

    <template #footer>
      <button type="button" class="btn-ghost !py-1.5 !px-4 text-xs" @click="close">
        关闭
      </button>
    </template>
  </GlassDialog>
</template>
