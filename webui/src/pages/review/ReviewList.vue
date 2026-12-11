<script setup lang="ts">
/**
 * 复核页左栏：岗位列表。纯展示，选中行由父组件用下标管（配合 j/k 快捷键）。
 */
import { nextTick, ref, watch } from "vue";
import type { AiPlanItem, ReviewJob, TrackingRecord } from "@/utils/reviewApi";
import {
  STATUS_LABEL,
  contactBadge,
  keyOf,
  replyBadge,
  statusOf,
} from "./helpers";

const props = defineProps<{
  jobs: ReviewJob[];
  selectedIndex: number;
  tracking: Record<string, TrackingRecord>;
  aiItems: Record<string, AiPlanItem>;
  emptyText: string;
}>();

defineEmits<{ (e: "select", index: number): void }>();

const rootEl = ref<HTMLElement | null>(null);

// 和老页面一样：键盘 j/k 移动选中项时，把当前行带进可视区
watch(
  () => props.selectedIndex,
  async () => {
    await nextTick();
    rootEl.value
      ?.querySelector<HTMLElement>(".item.sel")
      ?.scrollIntoView({ block: "nearest" });
  },
);
</script>

<template>
  <div ref="rootEl" class="h-full overflow-y-auto" role="listbox" aria-label="岗位列表">
    <div v-if="!jobs.length" class="empty">{{ emptyText }}</div>

    <button
      v-for="(j, i) in jobs"
      :key="'row-' + i"
      type="button"
      role="option"
      :aria-selected="i === selectedIndex"
      class="item"
      :class="{ sel: i === selectedIndex }"
      @click="$emit('select', i)"
    >
      <div class="r1">
        <span class="t">{{ j.title || "(无标题)" }}</span>
        <span class="sal">{{ j.salary || "" }}</span>
      </div>
      <div class="r2">
        <span class="badge" :class="'b-' + statusOf(j, tracking)">
          {{ STATUS_LABEL[statusOf(j, tracking)] || statusOf(j, tracking) }}
        </span>
        <span
          v-if="contactBadge(j)"
          class="badge"
          :class="contactBadge(j)!.cls"
          :title="contactBadge(j)!.title"
        >{{ contactBadge(j)!.label }}</span>
        <span
          v-if="replyBadge(j, tracking)"
          class="badge"
          :class="replyBadge(j, tracking)!.cls"
          :title="replyBadge(j, tracking)!.title"
        >{{ replyBadge(j, tracking)!.label }}</span>
        <span>{{ j.company || "" }}</span>
        <span v-if="j.location">· {{ j.location }}</span>
        <span v-if="!keyOf(j)" class="no-id">无ID</span>
        <span v-if="aiItems[keyOf(j)]" class="ai-mini">
          AI {{ aiItems[keyOf(j)].score }}
        </span>
      </div>
    </button>
  </div>
</template>

<style scoped>
.empty {
  padding: 40px 20px;
  color: var(--fg-subtle);
  text-align: center;
  font-size: 13px;
  line-height: 1.7;
}
.item {
  display: block;
  width: 100%;
  text-align: left;
  padding: 10px 14px;
  border-bottom: 1px solid var(--bg-border);
  border-left: 3px solid transparent;
  background: transparent;
  color: inherit;
  cursor: pointer;
  transition: background 0.12s ease, border-color 0.12s ease;
}
.item:hover {
  background: var(--glass-bg-hover);
}
.item.sel {
  background: var(--glass-bg-active);
  border-left-color: var(--accent);
}
.r1 {
  display: flex;
  justify-content: space-between;
  gap: 8px;
  align-items: baseline;
}
.t {
  font-weight: 600;
  font-size: 13.5px;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
.sal {
  color: var(--success);
  font-size: 12.5px;
  white-space: nowrap;
  font-variant-numeric: tabular-nums;
}
.r2 {
  color: var(--fg-subtle);
  font-size: 12px;
  margin-top: 2px;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
.r2 > span + span {
  margin-left: 4px;
}
.badge {
  display: inline-block;
  font-size: 11px;
  padding: 1px 6px;
  border-radius: 4px;
  margin-right: 4px;
  vertical-align: 1px;
  white-space: nowrap;
}
.b-new {
  background: rgba(55, 138, 221, 0.14);
  color: var(--status-running);
}
.b-shortlisted {
  background: rgba(186, 117, 23, 0.14);
  color: var(--warning);
}
.b-skipped {
  background: var(--glass-bg);
  color: var(--fg-subtle);
}
.b-applied {
  background: rgba(47, 158, 99, 0.14);
  color: var(--success);
}
.b-reply {
  background: rgba(55, 138, 221, 0.14);
  color: var(--status-running);
}
.b-dm {
  background: rgba(212, 182, 74, 0.16);
  color: #b08818;
}
.b-need {
  background: rgba(224, 146, 90, 0.16);
  color: #c46f36;
}
:global(:root.dark) .b-dm {
  color: #d4b64a;
}
:global(:root.dark) .b-need {
  color: #e0925a;
}
.no-id {
  color: var(--danger);
  font-size: 11px;
}
.ai-mini {
  font-size: 11px;
  color: var(--fg-subtle);
  margin-left: 6px;
}
</style>
