<!--
  config.yaml 解析失败时的横幅。

  没有它的话，配置读不出来就静默回退到「全部默认值」——用户改了半天的设置
  没生效，界面一切正常，无从查起。这里把原因直接摆出来。
-->
<script setup lang="ts">
import NoticeBar from "@/components/NoticeBar.vue";

defineProps<{ error: string }>();
const emit = defineEmits<{ (e: "dismiss"): void }>();
</script>

<template>
  <NoticeBar level="important" @dismiss="emit('dismiss')">
    <p class="text-sm font-medium">配置文件读取失败，当前用的是默认设置</p>
    <p class="text-[11px] mt-0.5 break-all opacity-80">{{ error }}</p>
    <p class="text-[11px] mt-1 opacity-80">
      检查 <code>config.yaml</code> 的缩进和引号（YAML 对缩进敏感），修好后重启程序。
    </p>
  </NoticeBar>
</template>
