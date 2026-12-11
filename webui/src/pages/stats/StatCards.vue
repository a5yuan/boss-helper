<script setup lang="ts">
/**
 * 顶部五个数字。主数字是草稿填写数，已送达退到副标题——
 * drafted 与 submitted 永远分开（ADR-0003 / ADR-0004）。
 */
import { computed } from "vue";
import type { StatsTotals } from "@/api";
import { formatMs, formatRate, formatTokens, formatWan } from "./format";

const props = defineProps<{
  totals: StatsTotals | null;
  loading: boolean;
}>();

interface CardItem {
  key: string;
  label: string;
  value: string;
  sub: string;
  tone?: "drafted" | "ai";
}

const cards = computed<CardItem[]>(() => {
  const t = props.totals;
  const idle = props.loading ? "加载中…" : "暂无数据";
  if (!t) {
    return [
      { key: "drafted", label: "草稿填写数", value: "—", sub: idle, tone: "drafted" },
      { key: "rate", label: "动作完成率", value: "—", sub: idle },
      { key: "today", label: "今日草稿", value: "—", sub: idle, tone: "drafted" },
      { key: "cost", label: "平均耗时", value: "—", sub: idle },
      { key: "tokens", label: "AI Token", value: "—", sub: idle, tone: "ai" },
    ];
  }

  const tokenTotal = (t.tokens_in || 0) + (t.tokens_out || 0);
  const rateSub = t.failed > 0
    ? `${t.attempts || 0} 次动作 · 未成 ${t.failed}`
    : `${t.attempts || 0} 次动作无一失败`;

  return [
    {
      key: "drafted",
      label: "草稿填写数",
      value: String(t.drafted || 0),
      sub: `已送达 ${t.submitted || 0}（对方收到）`,
      tone: "drafted",
    },
    {
      key: "rate",
      label: "动作完成率",
      value: formatRate(t.success_rate),
      sub: rateSub,
    },
    {
      key: "today",
      label: "今日草稿",
      value: String(t.today_drafted || 0),
      sub: `今日已送达 ${t.today_submitted || 0}`,
      tone: "drafted",
    },
    {
      key: "cost",
      label: "平均耗时",
      value: formatMs(t.avg_duration_ms),
      sub: "单次投递平均",
    },
    {
      key: "tokens",
      label: "AI Token",
      value: tokenTotal ? formatTokens(tokenTotal) : "—",
      sub: `${t.ai_calls || 0} 次调用 · 入 ${formatWan(t.tokens_in)} / 出 ${formatWan(t.tokens_out)}`,
      tone: "ai",
    },
  ];
});
</script>

<template>
  <div class="grid grid-cols-2 md:grid-cols-3 xl:grid-cols-5 gap-3">
    <div v-for="c in cards" :key="c.key" class="card stat-card">
      <div class="stat-k">
        <span v-if="c.tone" class="stat-dot" :class="`is-${c.tone}`"></span>
        {{ c.label }}
      </div>
      <div class="stat-v tabular-nums" :class="c.tone ? `tone-${c.tone}` : ''">
        {{ c.value }}
      </div>
      <div class="stat-s">{{ c.sub }}</div>
    </div>
  </div>
</template>

<style scoped>
.stat-card {
  padding: 12px 14px;
  min-width: 0;
}
.stat-k {
  display: flex;
  align-items: center;
  gap: 5px;
  font-size: 12px;
  color: var(--fg-muted);
}
.stat-dot {
  width: 6px;
  height: 6px;
  border-radius: 999px;
  flex: none;
}
.stat-dot.is-drafted {
  background: var(--c-drafted);
}
.stat-dot.is-ai {
  background: var(--c-ai);
}
.stat-v {
  margin-top: 3px;
  font-size: 25px;
  font-weight: 700;
  line-height: 1.2;
  color: var(--fg);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
.tone-drafted {
  color: var(--c-drafted);
}
.tone-ai {
  color: var(--c-ai);
}
.stat-s {
  margin-top: 2px;
  font-size: 11px;
  color: var(--fg-subtle);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
</style>
