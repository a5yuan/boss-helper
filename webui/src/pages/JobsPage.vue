<script setup lang="ts">
/**
 * 岗位页（ADR-0018）：只负责浏览 / 筛选 / 导出岗位数据，不在这里投递。
 *
 * 直接复用现有 ResultTable —— 它本来就是「看数据」的组件。
 */
import ResultTable from "@/components/ResultTable.vue";
</script>

<template>
  <div class="h-full w-full p-4 min-h-0 flex flex-col">
    <ResultTable />
  </div>
</template>
