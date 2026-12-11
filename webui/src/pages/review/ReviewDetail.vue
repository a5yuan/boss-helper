<script setup lang="ts">
/**
 * 复核页右栏：岗位详情 + AI 评分 + 招呼语编辑 + 状态动作。
 *
 * 动作只往上抛事件，HTTP 调用和状态刷新全在 ReviewPage —— 详情组件不该
 * 自己偷偷改列表，否则筛选/选中项会和老页面的行为走岔。
 */
import { computed, nextTick, ref, watch } from "vue";
import type { AiPlanItem, ReviewJob, ReviewStatus } from "@/utils/reviewApi";
import {
  contactNotice,
  keyOf,
  scoreClass,
  verdictText,
} from "./helpers";

const props = defineProps<{
  job: ReviewJob | null;
  status: string;
  ai: AiPlanItem | null;
  /** chat（BOSS）/ email（小红书）：邮件通道没有「点沟通填招呼语」 */
  channel: string;
}>();

const emit = defineEmits<{
  (e: "set-status", status: ReviewStatus): void;
  (e: "focus"): void;
  (e: "greet"): void;
  (e: "save-greeting", id: string, text: string): void;
}>();

const sid = computed(() => keyOf(props.job));
const rootEl = ref<HTMLElement | null>(null);

// 换一条岗位时详情回到顶部：老页面每次 innerHTML 重绘，滚动位置天然归零
watch(sid, async () => {
  await nextTick();
  rootEl.value?.scrollTo({ top: 0, behavior: "auto" });
});
const notice = computed(() => (props.job ? contactNotice(props.job) : null));
const skills = computed(() => props.job?.skills || []);
const welfare = computed(() => props.job?.welfare || []);

// 招呼语草稿：切岗位或计划刷新时重填；失焦保存
const greeting = ref("");
watch(
  [() => sid.value, () => props.ai?.greeting],
  () => {
    greeting.value = props.ai?.greeting || "";
  },
  { immediate: true },
);

function onGreetingBlur() {
  if (!sid.value) return;
  emit("save-greeting", sid.value, greeting.value);
}
</script>

<template>
  <div v-if="!job" ref="rootEl" class="empty">选择左侧岗位开始复核</div>

  <div v-else ref="rootEl" class="flex min-h-full flex-col">
    <h2 class="d-title">{{ job.title || "(无标题)" }}</h2>
    <div class="d-sub">
      <span class="d-sal">{{ job.salary || "" }}</span>
      <span v-if="job.location"> · {{ job.location }}</span>
      <span v-if="job.experience || job.degree">
        · {{ job.experience || "" }} / {{ job.degree || "" }}
      </span>
      <span v-if="job.company">
        · {{ job.company }} {{ job.company_stage || "" }}
        {{ job.company_scale || "" }}
      </span>
    </div>

    <div v-if="skills.length || welfare.length" class="chips">
      <span v-for="s in skills" :key="'sk-' + s" class="chip">{{ s }}</span>
      <span v-for="w in welfare" :key="'wf-' + w" class="chip">{{ w }}</span>
    </div>

    <div v-if="notice" class="note" :class="'note-' + notice.tone">
      {{ notice.text }}
    </div>

    <div v-if="ai" class="ai-box">
      <div class="ai-head">
        <span class="ai-score" :class="scoreClass(ai.score)">{{ ai.score }}</span>
        <b>{{ verdictText(ai.verdict) }}</b>
        <span class="ai-tag">简历：{{ ai.resume || "-" }}</span>
      </div>
      <ul v-if="ai.reasons?.length" class="ai-reasons">
        <li v-for="(r, i) in ai.reasons" :key="'r-' + i">{{ r }}</li>
      </ul>
      <ul v-if="ai.gaps?.length" class="ai-reasons ai-gaps">
        <li v-for="(g, i) in ai.gaps" :key="'g-' + i">不匹配：{{ g }}</li>
      </ul>
      <div class="ai-greet-label">招呼语（可编辑，失焦自动保存）</div>
      <textarea
        v-model="greeting"
        class="ai-greet"
        rows="5"
        :disabled="!job.encrypt_job_id"
        @blur="onGreetingBlur"
      ></textarea>
    </div>

    <div class="sect">
      <h3>职位描述</h3>
      <pre>{{ job.jd || "（未采集到 JD）" }}</pre>
    </div>

    <div v-if="job.company_intro" class="sect">
      <h3>公司简介</h3>
      <pre>{{ job.company_intro }}</pre>
    </div>

    <div class="sect">
      <h3>招聘者</h3>
      <div class="boss-line">{{ job.boss_name || "" }} · {{ job.boss_title || "" }}</div>
    </div>

    <div class="actions">
      <button
        type="button"
        class="btn-ghost !py-2 text-xs"
        :class="{ 'is-done': status === 'applied' }"
        :disabled="status === 'applied'"
        @click="emit('set-status', 'applied')"
      >已投 <kbd>A</kbd></button>
      <button
        type="button"
        class="btn-ghost !py-2 text-xs"
        @click="emit('set-status', 'shortlisted')"
      >收藏 <kbd>L</kbd></button>
      <button
        type="button"
        class="btn-ghost !py-2 text-xs"
        @click="emit('set-status', 'skipped')"
      >跳过 <kbd>S</kbd></button>

      <template v-if="channel !== 'email'">
        <button
          type="button"
          class="btn-primary !py-2 text-xs"
          :disabled="!sid"
          @click="emit('focus')"
        >定位并沟通 <kbd>Enter</kbd></button>
        <button
          type="button"
          class="btn-ghost !py-2 text-xs"
          :disabled="!sid"
          @click="emit('greet')"
        >填招呼语 <kbd>G</kbd></button>
      </template>
      <span v-else class="email-hint">
        邮件通道：用顶部「邮件预览」确认草稿后发送，没有站内沟通这一步。
      </span>
    </div>

    <div class="hint">
      <template v-if="job.encrypt_job_id">
        岗位ID: <code>{{ job.encrypt_job_id }}</code>
      </template>
      <template v-else-if="job.security_id">
        仅有会话内 securityId（旧数据），刷新页面后定位会失效
      </template>
      <template v-else>这条记录缺少岗位 ID，请重新采集</template>
    </div>
  </div>
</template>

<style scoped>
.empty {
  padding: 48px 24px;
  color: var(--fg-subtle);
  text-align: center;
  font-size: 13px;
}
.d-title {
  font-size: 19px;
  font-weight: 700;
  margin: 0 0 4px;
  color: var(--fg);
}
.d-sub {
  color: var(--fg-muted);
  font-size: 13px;
  margin-bottom: 14px;
  line-height: 1.7;
}
.d-sal {
  color: var(--success);
  font-weight: 600;
}
.chips {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  margin: 10px 0;
}
.chip {
  background: var(--glass-bg);
  border: 1px solid var(--glass-border);
  border-radius: var(--radius-pill);
  padding: 2px 8px;
  font-size: 12px;
  color: var(--fg-muted);
}
.note {
  font-size: 12px;
  margin: 4px 0 10px;
  line-height: 1.6;
}
.note-dm {
  color: #b08818;
}
.note-none {
  color: #c46f36;
}
:global(:root.dark) .note-dm {
  color: #d4b64a;
}
:global(:root.dark) .note-none {
  color: #e0925a;
}
.ai-box {
  border: 1px solid var(--glass-border);
  border-radius: var(--radius-md);
  padding: 10px 12px;
  margin: 10px 0;
  background: var(--glass-bg);
}
.ai-head {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-bottom: 6px;
}
.ai-score {
  font-size: 18px;
  font-weight: 700;
  padding: 0 8px;
  border-radius: 6px;
  background: var(--bg-raised);
}
.ai-score.hi {
  color: var(--success);
}
.ai-score.mid {
  color: var(--warning);
}
.ai-score.lo {
  color: var(--danger);
}
.ai-tag {
  font-size: 12px;
  color: var(--fg-subtle);
}
.ai-reasons {
  margin: 6px 0 0 18px;
  padding: 0;
  font-size: 13px;
  line-height: 1.7;
  color: var(--fg-muted);
}
.ai-reasons li {
  margin: 0;
}
.ai-gaps {
  color: var(--danger);
}
.ai-greet-label {
  font-size: 12px;
  color: var(--fg-subtle);
  margin-top: 8px;
}
.ai-greet {
  width: 100%;
  box-sizing: border-box;
  margin-top: 6px;
  background: var(--bg-raised);
  color: var(--fg);
  border: 1px solid var(--glass-border);
  border-radius: 6px;
  padding: 8px;
  font-size: 13px;
  line-height: 1.6;
  resize: vertical;
  font-family: inherit;
}
.ai-greet:disabled {
  opacity: 0.6;
}
.sect {
  margin-top: 18px;
}
.sect h3 {
  font-size: 12px;
  text-transform: uppercase;
  letter-spacing: 0.8px;
  color: var(--fg-subtle);
  margin: 0 0 8px;
  font-weight: 600;
}
pre {
  white-space: pre-wrap;
  word-break: break-word;
  background: var(--glass-bg);
  border: 1px solid var(--glass-border);
  border-radius: 8px;
  padding: 14px;
  margin: 0;
  font: 13px/1.65 inherit;
  color: var(--fg-muted);
}
.boss-line {
  color: var(--fg-muted);
  font-size: 13px;
}
.actions {
  position: sticky;
  bottom: 0;
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  padding: 12px 0;
  margin-top: 8px;
  background: linear-gradient(transparent, var(--bg-panel) 30%);
}
.btn-ghost.is-done {
  color: var(--success);
  border-color: rgba(47, 158, 99, 0.35);
}
kbd {
  background: var(--glass-bg);
  border: 1px solid var(--glass-border);
  border-bottom-width: 2px;
  border-radius: 4px;
  padding: 0 5px;
  font-size: 11px;
  color: var(--fg-subtle);
}
.email-hint {
  font-size: 12px;
  color: var(--fg-subtle);
}
.hint {
  color: var(--fg-subtle);
  font-size: 12px;
  margin-top: 4px;
}
.hint code {
  font-family: var(--font-mono, monospace);
}
</style>
