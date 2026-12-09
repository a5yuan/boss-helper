<!--
  自动更新提示条（ADR-0014）。

  启动时查一次 GitHub Releases：查出新版本才出现，查不到 / 网络失败就安静地
  不显示——后台检查不该因为一次抖动打扰用户。点击「立即更新」后轮询
  /api/update/status 显示下载进度；起完 updater 后端会退出主进程并重启。

  没有 sha256 的发布不给自动安装：应用自己下载 exe 换掉自己时，哈希是唯一
  能发现「下载被篡改 / 断包」的手段（ADR-0014）。
-->
<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from "vue";
import { api, type UpdateInfo, type UpdateStatus } from "@/api";
import NoticeBar from "./NoticeBar.vue";

const CHECK_TIMEOUT_MS = 8000;
const POLL_MS = 700;

const info = ref<UpdateInfo | null>(null);
const status = ref<UpdateStatus | null>(null);
const dismissed = ref(false);
const applying = ref(false);
let pollTimer: number | undefined;

const hasUpdate = computed(() => !!info.value?.has_update);
const canAutoInstall = computed(
  () => !!(info.value?.sha256 && info.value?.download_url)
);
const show = computed(() => !dismissed.value && hasUpdate.value);
const stage = computed(() => status.value?.stage ?? "idle");
const failure = computed(() =>
  stage.value === "error" ? status.value?.error || "更新失败" : ""
);

const level = computed<"info" | "warning">(() =>
  failure.value || !canAutoInstall.value ? "warning" : "info"
);

const downloadPercent = computed(() => {
  const s = status.value;
  if (!s || !s.total || s.total <= 0) return null;
  return Math.min(100, Math.round((s.done / s.total) * 100));
});

const progressText = computed(() => {
  const s = status.value;
  if (stage.value !== "downloading") return "";
  const mb = (n: number) => (n / (1024 * 1024)).toFixed(1);
  if (s && s.total > 0) return `${mb(s.done)} / ${mb(s.total)} MB`;
  if (s && s.done > 0) return `已下载 ${mb(s.done)} MB`;
  return "";
});

const message = computed(() => {
  const v = info.value;
  if (!v) return "";
  if (!canAutoInstall.value) {
    return `发现新版本 ${v.latest_version}，但这次发布缺少校验文件，无法自动安装`;
  }
  if (stage.value === "checking") return "正在检查更新…";
  if (stage.value === "downloading") {
    return downloadPercent.value === null
      ? "正在下载更新…"
      : `正在下载更新 ${downloadPercent.value}%`;
  }
  if (stage.value === "applying") return "正在校验并准备替换…";
  if (stage.value === "restarting") return "更新已就绪，即将重启";
  if (failure.value) return `更新失败：${failure.value}`;
  return `发现新版本 ${v.latest_version}（当前 ${v.current_version}）`;
});

async function check() {
  // 后端 5 秒硬超时；客户端多留 3 秒兜底，避免请求卡住时没有结果。
  const controller = new AbortController();
  const timer = window.setTimeout(() => controller.abort(), CHECK_TIMEOUT_MS);
  try {
    info.value = await api.checkUpdate(controller.signal);
  } catch {
    // 查不到新版本 / 网络抖动：不打扰
    info.value = null;
  } finally {
    window.clearTimeout(timer);
  }
}

function stopPolling() {
  if (pollTimer !== undefined) {
    window.clearInterval(pollTimer);
    pollTimer = undefined;
  }
}

async function pollOnce() {
  try {
    const s = await api.updateStatus();
    status.value = s;
    if (s.stage === "restarting") {
      // 主进程马上退出，后续请求会断；这里主动停，别刷错误
      stopPolling();
      return;
    }
    if (!s.running) {
      stopPolling();
      if (s.stage === "error") applying.value = false;
    }
  } catch {
    // 主进程退出瞬间的连接中断是预期内的，保持最后一次状态即可
    stopPolling();
  }
}

function startPolling() {
  stopPolling();
  pollTimer = window.setInterval(pollOnce, POLL_MS);
  void pollOnce();
}

async function install() {
  if (!canAutoInstall.value || applying.value) return;
  applying.value = true;
  status.value = null;
  try {
    const res = await api.applyUpdate();
    if (!res.ok) throw new Error(res.error || "更新启动失败");
    startPolling();
  } catch (e) {
    applying.value = false;
    status.value = {
      running: false,
      stage: "error",
      done: 0,
      total: 0,
      version: info.value?.latest_version || "",
      error: (e as Error)?.message || "更新启动失败",
    };
  }
}

function manualDownload() {
  if (info.value?.download_url) {
    window.open(info.value.download_url, "_blank", "noopener");
  }
}

onMounted(() => {
  void check();
});

onBeforeUnmount(stopPolling);
</script>

<template>
  <NoticeBar v-if="show" :level="level" @dismiss="dismissed = true">
    <template #default="{ text }">
      <div class="flex items-center gap-x-3 gap-y-1 flex-wrap">
        <p class="text-sm" :class="text">{{ message }}</p>
        <button
          v-if="canAutoInstall && !applying && !failure"
          type="button"
          class="text-xs px-2.5 py-1 rounded-full border border-current hover:bg-bg-raised transition-colors"
          :class="text"
          @click="install"
        >
          立即更新
        </button>
        <button
          v-else-if="!canAutoInstall"
          type="button"
          class="text-xs px-2.5 py-1 rounded-full border border-current hover:bg-bg-raised transition-colors"
          :class="text"
          @click="manualDownload"
        >
          手动下载
        </button>
        <span v-if="progressText" class="text-xs tabular-nums" :class="text">
          {{ progressText }}
        </span>
      </div>
    </template>
  </NoticeBar>
</template>
