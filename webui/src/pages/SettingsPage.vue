<script setup lang="ts">
/**
 * 设置页（ADR-0018）：模型 / 简历 / 提示词 / 邮件 四组。
 *
 * 现状：壳阶段占位。原设置是 SettingsDialog（1136 行弹窗，含模型/简历/提示词/邮件四组）。
 * 下一步把它从弹窗转成整页（见 ADR-0018 决策 5）。转换完成前先给占位 + 打开旧弹窗。
 */
import { ref } from "vue";
import SettingsDialog from "@/components/SettingsDialog.vue";

const showDialog = ref(false);
</script>

<template>
  <div class="h-full w-full p-6 min-h-0 flex items-center justify-center">
    <div class="card max-w-md w-full p-8 text-center">
      <h2 class="text-base font-semibold text-fg mb-2">设置</h2>
      <p class="text-sm text-fg-muted mb-6 leading-relaxed">
        模型、简历、提示词、邮件四组配置。新版正在做成整页，
        暂时还是用弹窗。
      </p>
      <button type="button" class="btn-primary w-full" @click="showDialog = true">
        打开设置弹窗
      </button>
    </div>

    <SettingsDialog v-model="showDialog" />
  </div>
</template>
