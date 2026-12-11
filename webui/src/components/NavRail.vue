<script setup lang="ts">
/**
 * 左侧悬浮导航栏（ADR-0018）。
 *
 * 窄图标条常驻，鼠标悬停滑出文字标签。5 个入口：操作/岗位/复核/统计 + 设置（沉底）。
 * 用 useNav 的 activePage 管当前页；点图标切页。
 */
import { useNav, type PageKey } from "@/composables/useNav";

const { activePage, setPage } = useNav();

interface NavItem {
  key: PageKey;
  label: string;
  icon: string; // SVG path 串（stroke 风格，24×24 viewBox）
}

// 图标：操作=播放三角 / 岗位=表格 / 复核=勾选 / 统计=柱状 / 设置=齿轮
const items: NavItem[] = [
  {
    key: "operation",
    label: "操作",
    icon: '<polygon points="5 3 19 12 5 21 5 3"/>',
  },
  {
    key: "jobs",
    label: "岗位",
    icon: '<rect x="3" y="4" width="18" height="16" rx="2"/><path d="M3 9h18M8 4v16"/>',
  },
  {
    key: "review",
    label: "复核",
    icon: '<path d="M9 11l3 3L22 4"/><path d="M21 12v7a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h11"/>',
  },
  {
    key: "stats",
    label: "分析统计",
    icon: '<path d="M3 3v18h18"/><rect x="7" y="12" width="3" height="6"/><rect x="12" y="8" width="3" height="10"/><rect x="17" y="5" width="3" height="13"/>',
  },
];

const settingsItem: NavItem = {
  key: "settings",
  label: "设置",
  icon: '<circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.65 1.65 0 0 0 .33 1.82l.06.06a2 2 0 1 1-2.83 2.83l-.06-.06a1.65 1.65 0 0 0-1.82-.33 1.65 1.65 0 0 0-1 1.51V21a2 2 0 1 1-4 0v-.09a1.65 1.65 0 0 0-1-1.51 1.65 1.65 0 0 0-1.82.33l-.06.06a2 2 0 1 1-2.83-2.83l.06-.06a1.65 1.65 0 0 0 .33-1.82 1.65 1.65 0 0 0-1.51-1H3a2 2 0 1 1 0-4h.09a1.65 1.65 0 0 0 1.51-1 1.65 1.65 0 0 0-.33-1.82l-.06-.06a2 2 0 1 1 2.83-2.83l.06.06a1.65 1.65 0 0 0 1.82.33H9a1.65 1.65 0 0 0 1-1.51V3a2 2 0 1 1 4 0v.09a1.65 1.65 0 0 0 1 1.51 1.65 1.65 0 0 0 1.82-.33l.06-.06a2 2 0 1 1 2.83 2.83l-.06.06a1.65 1.65 0 0 0-.33 1.82V9a1.65 1.65 0 0 0 1.51 1H21a2 2 0 1 1 0 4h-.09a1.65 1.65 0 0 0-1.51 1z"/>',
};
</script>

<template>
  <nav class="nav-rail" aria-label="主导航">
    <button
      v-for="it in items"
      :key="it.key"
      type="button"
      class="nav-item"
      :class="{ 'is-on': activePage === it.key }"
      :title="it.label"
      @click="setPage(it.key)"
    >
      <span class="nav-icon">
        <svg
          xmlns="http://www.w3.org/2000/svg"
          width="18"
          height="18"
          viewBox="0 0 24 24"
          fill="none"
          stroke="currentColor"
          stroke-width="2"
          stroke-linecap="round"
          stroke-linejoin="round"
          aria-hidden="true"
          v-html="it.icon"
        />
      </span>
      <span class="nav-label">{{ it.label }}</span>
    </button>

    <div class="flex-1"></div>

    <button
      type="button"
      class="nav-item"
      :class="{ 'is-on': activePage === settingsItem.key }"
      :title="settingsItem.label"
      @click="setPage(settingsItem.key)"
    >
      <span class="nav-icon">
        <svg
          xmlns="http://www.w3.org/2000/svg"
          width="18"
          height="18"
          viewBox="0 0 24 24"
          fill="none"
          stroke="currentColor"
          stroke-width="2"
          stroke-linecap="round"
          stroke-linejoin="round"
          aria-hidden="true"
          v-html="settingsItem.icon"
        />
      </span>
      <span class="nav-label">{{ settingsItem.label }}</span>
    </button>
  </nav>
</template>

<style scoped>
.nav-rail {
  width: 60px;
  flex-shrink: 0;
  display: flex;
  flex-direction: column;
  align-items: stretch;
  gap: 2px;
  padding: 10px 0;
  background: var(--bg-panel);
  border-right: 1px solid var(--bg-border);
  overflow: hidden;
  transition: width 0.22s cubic-bezier(0.2, 0, 0, 1);
  position: relative;
  z-index: 5;
}
.nav-rail:hover {
  width: 184px;
  box-shadow: 2px 0 12px rgba(0, 0, 0, 0.06);
}
.nav-item {
  display: flex;
  align-items: center;
  gap: 12px;
  height: 42px;
  padding: 0 18px;
  cursor: pointer;
  color: var(--fg-muted);
  white-space: nowrap;
  position: relative;
  flex-shrink: 0;
  transition: color 0.15s, background 0.15s;
}
.nav-item:hover {
  color: var(--fg);
  background: var(--glass-bg-hover);
}
.nav-item.is-on {
  color: var(--accent);
}
.nav-item.is-on::before {
  content: "";
  position: absolute;
  left: 0;
  top: 9px;
  bottom: 9px;
  width: 3px;
  border-radius: 0 3px 3px 0;
  background: var(--accent);
}
.nav-icon {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
  width: 24px;
  height: 24px;
}
.nav-label {
  font-size: 13px;
  opacity: 0;
  transition: opacity 0.15s;
  pointer-events: none;
}
.nav-rail:hover .nav-label {
  opacity: 1;
}
.nav-item.is-on .nav-label {
  font-weight: 500;
}
</style>
