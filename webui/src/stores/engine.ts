import { defineStore } from "pinia";
import { watch } from "vue";
import {
  api,
  type City,
  type EngineConfig,
  type Job,
  type PlatformInfo,
  type StartParams,
} from "@/api";
import { tracer } from "@/utils/tracer";
import { useSound } from "@/composables/useSound";
import {
  addOpenPlatform,
  normalizeFailedStage,
  normalizeOpenPlatforms,
  removeOpenPlatform,
  type FailedStage,
} from "@/utils/platformTabs";
import {
  loadParamsFor,
  resetParamsFor,
  saveParamsFor,
} from "@/utils/platformParams";

/** 解析薪资文本 → [min, max]（单位 K）。无法解析返回 null。 */
function parseSalary(text?: string): [number, number] | null {
  if (!text) return null;
  const s = String(text);
  if (/\/(天|时|小时)|元\/(天|时|小时)/.test(s)) return null;
  let m = s.match(/(\d+(?:\.\d+)?)\s*[-~―]\s*(\d+(?:\.\d+)?)\s*[Kk]/);
  if (m) return [parseFloat(m[1]), parseFloat(m[2])];
  m = s.match(/(\d+(?:\.\d+)?)\s*万?\s*[-~―]\s*(\d+(?:\.\d+)?)\s*万/);
  if (m) return [parseFloat(m[1]) * 10, parseFloat(m[2]) * 10];
  m = s.match(/(\d+(?:\.\d+)?)\s*千?\s*[-~―]\s*(\d+(?:\.\d+)?)\s*千/);
  if (m) return [parseFloat(m[1]), parseFloat(m[2])];
  m = s.match(/(\d+(?:\.\d+)?)\s*[Kk]/);
  if (m) return [parseFloat(m[1]), parseFloat(m[1])];
  return null;
}

export interface LogEntry {
  id: number;
  level: string;
  msg: string;
  taskId?: string;
  platform?: string;
}

export interface PendingAction {
  reason: string;
  kind: string;
}

export type EngineState =
  | "idle"
  | "running"
  | "paused"
  | "waiting"
  | "done"
  | "stopped"
  | "error";

/** 单个任务的完整状态。界面上的「当前任务」只是其中一个。 */
export interface TaskState {
  taskId: string;
  platform: string;
  state: EngineState;
  running: boolean;
  progress: { done: number; total: number; stats: Record<string, number> };
  logs: LogEntry[];
  pendingAction: PendingAction | null;
  jobs: Job[];
  resultFiles: string[];
  currentFile: string | null;
  errorMsg: string;
  /** 失败发生在哪一段（ADR-0013）；老后端没这个字段时为 null */
  failedStage: FailedStage;
  stopping: boolean;
  pausing: boolean;
  seamlessMode: boolean;
}

/** 没有对应任务时，结果先按平台寄存在这里。 */
export interface DetachedResults {
  jobs: Job[];
  resultFiles: string[];
  currentFile: string | null;
}

interface State {
  config: EngineConfig | null;
  /** 当前标签平台的运行参数（编辑面）。按平台缓存在 paramsByPlatform。 */
  params: StartParams;
  /**
   * 每个平台的运行参数快照。切平台时先存这里的、再取目标平台的，
   * 两个平台来回切不会互相覆盖。`params` 始终是 `paramsByPlatform[site]` 的编辑面。
   */
  paramsByPlatform: Record<string, StartParams>;
  /** 标签栏当前打开的 platforms，按打开顺序；持久化在 localStorage。 */
  openPlatforms: string[];
  tasks: Record<string, TaskState>;
  taskOrder: string[];
  activeTaskId: string | null;
  platforms: PlatformInfo[];
  detachedResults: Record<string, DetachedResults>;
  cities: City[];
  citiesRefreshing: boolean;
  isFullscreen: boolean; // 新增全屏状态
  initialized: boolean;
  // WS 是全局连接，不是任务级状态；对外仍以只读 getter 暴露
  _wsConnected: boolean;
  // 没有任务承载时（例如启动校验失败）的提示
  _startError: string;
}

const EMPTY_PROGRESS = { done: 0, total: 0, stats: {} as Record<string, number> };
const TERMINAL_STATES = ["done", "stopped", "error", "idle"];

function createTaskState(taskId: string, platform: string): TaskState {
  return {
    taskId,
    platform,
    state: "idle",
    running: false,
    progress: { done: 0, total: 0, stats: {} },
    logs: [],
    pendingAction: null,
    jobs: [],
    resultFiles: [],
    currentFile: null,
    errorMsg: "",
    failedStage: null,
    stopping: false,
    pausing: false,
    seamlessMode: false,
  };
}

/** 某平台最新的任务（taskOrder 末尾优先），没有返回 null。 */
function latestTaskFor(s: State, platform: string): TaskState | null {
  for (let i = s.taskOrder.length - 1; i >= 0; i--) {
    const t = s.tasks[s.taskOrder[i]];
    if (t && t.platform === platform) return t;
  }
  return null;
}

/**
 * 当前查看的任务：
 * 1. activeTaskId 指向的任务且平台与 params.site 一致；
 * 2. 否则取 taskOrder 里最后一个同平台任务；
 * 3. 都没有就是 null。
 */
function pickActiveTask(s: State): TaskState | null {
  const pinned = s.activeTaskId ? s.tasks[s.activeTaskId] : null;
  if (pinned && pinned.platform === s.params.site) return pinned;
  return latestTaskFor(s, s.params.site);
}

let logSeq = 0;
let ws: WebSocket | null = null;
const sound = useSound();

// 打开集合 / 上次用的平台：界面偏好，存 localStorage 就够（ADR-0013 待定项）
const OPEN_PLATFORMS_KEY = "boss-helper:open-platforms";
const LAST_PLATFORM_KEY = "boss-helper:last-platform";

function readStored(key: string): unknown {
  try {
    const raw = localStorage.getItem(key);
    return raw ? JSON.parse(raw) : null;
  } catch {
    return null;
  }
}

function writeStored(key: string, value: unknown) {
  try {
    localStorage.setItem(key, JSON.stringify(value));
  } catch {
    /* 隐私模式 / 配额满：界面偏好丢了不影响主流程 */
  }
}

const DEFAULT_PARAMS: StartParams = {
  count: 20,
  site: "",
  browser_type: "chrome",
  safe_mode: true,
  fast: false,
  speed: "slow",
  new_chrome: false,
  tag: null,
  keyword_search: true,
  query: "",
  city_code: null,
  city_name: null,
  salary_min: null,
  salary_max: null,
  tag_sync: true,
  onboarding_completed: false,
  job_type: "",
  degrees: [],
  experience: [],
  salary_fuzzy: false,
};

function defaultParams(site: string): StartParams {
  return { ...DEFAULT_PARAMS, site, degrees: [], experience: [] };
}

function cloneParams(p: StartParams): StartParams {
  return {
    ...p,
    degrees: [...(p.degrees || [])],
    experience: [...(p.experience || [])],
  };
}

/** 后端字段优先，缺的用默认值补齐；数组字段保证是新数组。 */
function mergeParams(
  base: StartParams,
  saved: Partial<StartParams> | null,
): StartParams {
  if (!saved) return base;
  const merged = { ...base, ...saved };
  merged.degrees = Array.isArray(saved.degrees) ? [...saved.degrees] : base.degrees;
  merged.experience = Array.isArray(saved.experience)
    ? [...saved.experience]
    : base.experience;
  return merged;
}

// 每个平台各自防抖，切平台不会把上一个平台还没落盘的编辑冲掉
const _saveTimers = new Map<string, ReturnType<typeof setTimeout>>();

function _scheduleSaveParams(platform: string, params: StartParams) {
  const prev = _saveTimers.get(platform);
  if (prev) clearTimeout(prev);
  _saveTimers.set(
    platform,
    setTimeout(() => {
      _saveTimers.delete(platform);
      // 静默：与原有保存行为一致，网络抖动不该打扰采集
      void saveParamsFor(platform, params).catch(() => {});
    }, 800),
  );
}

export const useEngine = defineStore("engine", {
  state: (): State => ({
    config: null,
    params: defaultParams(""),
    paramsByPlatform: {},
    openPlatforms: [],
    tasks: {},
    taskOrder: [],
    activeTaskId: null,
    platforms: [],
    detachedResults: {},
    cities: [],
    citiesRefreshing: false,
    isFullscreen: false,
    initialized: false,
    _wsConnected: false,
    _startError: "",
  }),

  getters: {
    // ── 任务选择 ──────────────────────────────────────────────────────────
    activeTask: (s): TaskState | null => pickActiveTask(s),
    multiTask: (s): boolean => s.taskOrder.length > 1,
    anyRunning: (s): boolean =>
      s.taskOrder.some((id) => !!s.tasks[id]?.running),

    // ── 兼容旧组件的只读投影（全部来自当前任务，没有时给原来的初始值） ──
    state(): EngineState {
      return this.activeTask?.state ?? "idle";
    },
    running(): boolean {
      return this.activeTask?.running ?? false;
    },
    selectedRunning(): boolean {
      return this.activeTask?.running ?? false;
    },
    progress(): { done: number; total: number; stats: Record<string, number> } {
      return this.activeTask?.progress ?? EMPTY_PROGRESS;
    },
    logs(): LogEntry[] {
      return this.activeTask?.logs ?? [];
    },
    pendingAction(): PendingAction | null {
      return this.activeTask?.pendingAction ?? null;
    },
    jobs(): Job[] {
      return (
        this.activeTask?.jobs ??
        this.detachedResults[this.params.site]?.jobs ??
        []
      );
    },
    resultFiles(): string[] {
      return (
        this.activeTask?.resultFiles ??
        this.detachedResults[this.params.site]?.resultFiles ??
        []
      );
    },
    currentFile(): string | null {
      return (
        this.activeTask?.currentFile ??
        this.detachedResults[this.params.site]?.currentFile ??
        null
      );
    },
    errorMsg(): string {
      return this._startError || this.activeTask?.errorMsg || "";
    },
    stopping(): boolean {
      return this.activeTask?.stopping ?? false;
    },
    pausing(): boolean {
      return this.activeTask?.pausing ?? false;
    },
    seamlessMode(): boolean {
      return this.activeTask?.seamlessMode ?? false;
    },
    wsConnected(): boolean {
      return this._wsConnected;
    },
    percent(): number {
      if (!this.progress.total) return 0;
      return Math.min(100, Math.round((this.progress.done / this.progress.total) * 100));
    },
    statusLabel(): string {
      return (
        {
          idle: "空闲",
          running: "运行中",
          paused: "已暂停",
          waiting: "等待操作",
          done: "已完成",
          stopped: "已停止",
          error: "出错",
        } as Record<string, string>
      )[this.state] || this.state;
    },
    canStart(): boolean {
      if (!this.config) return false;
      if (this.params.keyword_search) return !!(this.params.query || "").trim();
      return true;
    },
  },

  actions: {
    // ── 平台 / 标签栏 ────────────────────────────────────────────────────
    async loadPlatforms() {
      try {
        const r = await api.getPlatforms();
        this.platforms = r.platforms || [];
        const available = this.platforms.map((p) => p.name);
        const lastUsed = this.resolveLastPlatform(available);

        // 打开集合从 localStorage 恢复；默认一格 = 上次用的平台
        this.openPlatforms = normalizeOpenPlatforms(
          readStored(OPEN_PLATFORMS_KEY),
          available,
          lastUsed,
        );
        if (lastUsed) {
          this.openPlatforms = addOpenPlatform(this.openPlatforms, lastUsed);
          this.params.site = lastUsed;
        } else if (!available.includes(this.params.site)) {
          this.params.site = available[0] ?? "";
        }
        this.persistOpenPlatforms();
        this.activeTaskId = latestTaskFor(this, this.params.site)?.taskId ?? null;

        // 参数已经初始化过（loadConfig 先跑）就补齐所有平台的缓存
        if (this.initialized) await this.loadAllPlatformParams();
      } catch (e) {
        this.pushLog("error", `加载平台列表失败: ${e}`);
      }
    },

    /** 上次用的平台：localStorage 优先，其次沿用它从旧后端读到的 site。 */
    resolveLastPlatform(available: string[]): string {
      const stored = readStored(LAST_PLATFORM_KEY);
      for (const candidate of [stored, this.params.site]) {
        if (typeof candidate === "string" && available.includes(candidate)) {
          return candidate;
        }
      }
      return available[0] ?? "";
    },

    persistOpenPlatforms() {
      writeStored(OPEN_PLATFORMS_KEY, this.openPlatforms);
    },

    platformLabel(platform: string): string {
      const hit = this.platforms.find((p) => p.name === platform);
      return hit?.display_name || platform;
    },

    taskFor(platform: string): TaskState | null {
      return latestTaskFor(this, platform);
    },

    /** 把一个平台加进打开集合（已经开着就是 no-op）。 */
    openPlatform(platform: string) {
      if (!platform) return;
      if (!this.platforms.some((p) => p.name === platform)) return;
      const next = addOpenPlatform(this.openPlatforms, platform);
      if (next === this.openPlatforms) return;
      this.openPlatforms = next;
      this.persistOpenPlatforms();
    },

    /**
     * 关一格。跑着的任务由调用方先确认并 stop；这里只关界面。
     * 参数保留在 paramsByPlatform 里 —— 关标签不是「忘掉配置」。
     * 至少保留一格：只剩一格时 no-op。
     */
    closePlatform(platform: string) {
      const next = removeOpenPlatform(this.openPlatforms, platform);
      if (next === this.openPlatforms) return;
      this.openPlatforms = next;
      this.persistOpenPlatforms();
      if (platform !== this.params.site) return;
      const target = next[next.length - 1] || this.platforms[0]?.name || "";
      if (target) this.selectPlatform(target);
    },

    // ── 运行参数（按平台） ───────────────────────────────────────────────
    /** 读一个平台的参数进缓存；当前标签正好是这个平台时同步到编辑面。 */
    async loadParamsForSite(site: string): Promise<StartParams> {
      let merged: StartParams;
      try {
        const saved = await loadParamsFor(site);
        merged = mergeParams(defaultParams(site), saved);
      } catch (e) {
        this.pushLog(
          "error",
          `加载 ${this.platformLabel(site) || site} 的运行参数失败: ${e}`,
        );
        merged = defaultParams(site);
      }
      merged.site = site || merged.site;
      if (merged.site) this.paramsByPlatform[merged.site] = merged;
      if (this.params.site === site) {
        Object.assign(this.params, cloneParams(merged), { site: merged.site });
      }
      return merged;
    },

    async loadAllPlatformParams() {
      const names = this.platforms.map((p) => p.name);
      await Promise.all(names.map((name) => this.loadParamsForSite(name)));
      const current = this.paramsByPlatform[this.params.site];
      if (current) {
        Object.assign(this.params, cloneParams(current), {
          site: this.params.site,
        });
      }
    },

    /** 把编辑面落进某个平台的缓存，并排一次防抖保存。 */
    persistParamsNow(platform: string) {
      if (!platform) return;
      const snapshot = cloneParams({ ...this.params, site: platform });
      this.paramsByPlatform[platform] = snapshot;
      _scheduleSaveParams(platform, snapshot);
    },

    /** params 的深度 watcher：任何编辑都归到当前标签的平台名下。 */
    onParamsChanged() {
      const platform = this.params.site;
      if (!platform) return;
      const snapshot = cloneParams(this.params);
      this.paramsByPlatform[platform] = snapshot;
      _scheduleSaveParams(platform, snapshot);
    },

    /**
     * 切标签 / 下拉框选平台。先存当前平台的参数，再取目标平台的。
     * 目标平台没打开过时自动开一格（ADR-0013 决策 3）。
     */
    selectPlatform(platform: string) {
      if (!platform || platform === this.params.site) return;
      const prev = this.params.site;
      if (prev) this.persistParamsNow(prev);

      this.params.site = platform;
      this.openPlatform(platform);
      writeStored(LAST_PLATFORM_KEY, platform);

      const cached = this.paramsByPlatform[platform];
      Object.assign(
        this.params,
        cached ? cloneParams(cached) : defaultParams(platform),
        { site: platform },
      );

      const task = latestTaskFor(this, platform);
      this.activeTaskId = task ? task.taskId : null;
    },

    /**
     * 确保 taskId 对应的任务存在。新建时如果当前平台没有任务、且该平台开着一格，
     * 就顺手把视图切过去，避免刷新后标签显示任务、面板却停在空闲状态。
     */
    ensureTask(taskId: string, platform: string): TaskState {
      if (!this.tasks[taskId]) {
        const hadForSite = latestTaskFor(this, this.params.site);
        this.tasks[taskId] = createTaskState(taskId, platform);
        this.taskOrder.push(taskId);
        if (
          !hadForSite &&
          platform !== this.params.site &&
          this.openPlatforms.includes(platform)
        ) {
          this.selectPlatform(platform);
        }
      }
      return this.tasks[taskId];
    },

    // ── 日志 ─────────────────────────────────────────────────────────────
    pushLog(level: string, msg: string, taskId?: string) {
      const task = taskId ? this.tasks[taskId] : this.activeTask;
      if (!task) return;
      task.logs.push({
        id: ++logSeq,
        level,
        msg,
        taskId: task.taskId,
        platform: task.platform,
      });
      if (task.logs.length > 2000) task.logs.splice(0, task.logs.length - 2000);
    },

    clearLogs(taskId?: string) {
      const task = taskId ? this.tasks[taskId] : this.activeTask;
      if (task) task.logs = [];
    },

    // ── 配置 / 参数 ──────────────────────────────────────────────────────
    async loadConfig() {
      try {
        this.config = await api.getConfig(this.params.browser_type);
        if (!this.initialized) {
          // 平台还没加载时先读当前这一份；loadPlatforms 随后补齐所有平台
          if (this.platforms.length) await this.loadAllPlatformParams();
          else await this.loadParamsForSite(this.params.site);
          watch(
            () => this.params,
            () => this.onParamsChanged(),
            { deep: true },
          );
          this.initialized = true;
        }
      } catch (e) {
        this.pushLog("error", `加载配置失败: ${e}`);
      }
    },

    async start() {
      const platform = this.params.site;
      if (this.params.keyword_search && !(this.params.query || "").trim()) {
        this._startError = "请先输入搜索关键词";
        return;
      }
      this._startError = "";
      this.openPlatform(platform);
      writeStored(LAST_PLATFORM_KEY, platform);
      tracer.startScope("start-collection");
      tracer.log({ layer: "FE-ACTION", fn: "engine:start", msg: "用户点击启动", scope: "start-collection", data: {
        platform,
        query: this.params.query,
        city: this.params.city_name,
        count: this.params.count,
      }});
      try {
        const r = await api.start(this.params);
        if (!r.ok || !r.task_id) {
          this._startError = r.error || "启动失败";
          this.pushLog("error", this._startError, this.taskFor(platform)?.taskId);
          tracer.log({ layer: "FE-ACTION", fn: "engine:start", msg: "启动失败", data: { error: this._startError }, scope: "start-collection" });
          tracer.endScope("start-collection");
          return;
        }

        // 新任务取代同平台上一个已结束任务，避免标签栏出现同一平台两条
        for (const id of [...this.taskOrder]) {
          if (this.tasks[id]?.platform === platform) delete this.tasks[id];
        }
        this.taskOrder = this.taskOrder.filter((id) => !!this.tasks[id]);

        const task = this.ensureTask(r.task_id, platform);
        task.state = "running";
        task.running = true;
        task.progress = { done: 0, total: this.params.count, stats: {} };
        task.seamlessMode = false;
        // 启动完成的任务就是新的查看目标
        this.params.site = platform;
        this.activeTaskId = r.task_id;
        this.connectWs();
      } catch (e) {
        this._startError = `启动失败: ${e}`;
        this.pushLog("error", this._startError, this.taskFor(platform)?.taskId);
        tracer.log({ layer: "FE-ACTION", fn: "engine:start", msg: "启动异常", data: { error: String(e) }, scope: "start-collection" });
        tracer.endScope("start-collection");
      }
    },

    async loadCities() {
      try {
        const r = await api.getCities();
        this.cities = r.cities || [];
      } catch (e) {
        this.pushLog("error", `加载城市列表失败: ${e}`);
      }
    },

    async refreshCities() {
      this.citiesRefreshing = true;
      try {
        const r = await api.refreshCities(this.params.browser_type);
        this.cities = r.cities || this.cities;
        if (!r.ok) this.pushLog("warn", r.error || "刷新城市列表失败");
        else this.pushLog("info", `城市列表已更新，共 ${this.cities.length} 个`);
      } catch (e) {
        this.pushLog("error", `刷新城市列表失败: ${e}`);
      } finally {
        this.citiesRefreshing = false;
      }
    },

    async saveConfig(patch: { browser_path?: string; output_dir?: string }) {
      try {
        const r = await api.saveConfig({
          browser_type: this.params.browser_type,
          ...patch,
        });
        if (this.config) {
          this.config.browser_path = r.browser_path;
          this.config.output_dir = r.output_dir;
        }
      } catch (e) {
        this.pushLog("error", `保存配置失败: ${e}`);
      }
    },

    async resetParams() {
      const platform = this.params.site;
      try {
        await resetParamsFor(platform);
        await this.loadParamsForSite(platform);
        this.pushLog(
          "info",
          `已把 ${this.platformLabel(platform)} 的运行配置重置为默认值`,
        );
      } catch (e) {
        this.pushLog("error", `重置配置失败: ${e}`);
      }
    },

    // ── 任务控制（全部按 task_id 作用，缺省为当前任务） ──────────────────
    async stop(taskId?: string) {
      const task = taskId ? this.tasks[taskId] : this.activeTask;
      if (!task || task.stopping) return;
      task.stopping = true;
      this.pushLog("warn", "已发送停止指令，等待当前条目收尾 ...", task.taskId);
      tracer.startScope("stop-collection");
      tracer.log({ layer: "FE-ACTION", fn: "engine:stop", msg: "用户点击停止", scope: "stop-collection" });
      try {
        await api.stop(task.taskId);
      } catch (e) {
        this.pushLog("error", `停止失败: ${e}`, task.taskId);
        tracer.log({ layer: "FE-ACTION", fn: "engine:stop", msg: "停止失败", data: { error: String(e) }, scope: "stop-collection" });
      }
      const started = Date.now();
      const poll = async () => {
        const current = this.tasks[task.taskId];
        if (!current || !current.stopping) return;
        if (Date.now() - started > 60000) {
          this.finishStop(task.taskId);
          return;
        }
        try {
          const s = await api.getStatus(task.taskId);
          // running 是全局字段，单任务是否结束只看它自己的 state
          if (TERMINAL_STATES.includes(s.state)) {
            this.finishStop(task.taskId);
            return;
          }
        } catch {
          /* 忽略瞬时网络错误，继续轮询 */
        }
        setTimeout(poll, 800);
      };
      setTimeout(poll, 800);
    },

    async pause(taskId?: string) {
      const task = taskId ? this.tasks[taskId] : this.activeTask;
      if (!task || task.pausing || task.state !== "running") return;
      task.pausing = true;
      this.pushLog("warn", "已发送暂停指令 ...", task.taskId);
      tracer.startScope("pause-collection");
      tracer.log({ layer: "FE-ACTION", fn: "engine:pause", msg: "用户点击暂停", scope: "pause-collection" });
      try {
        await api.pause(task.taskId);
      } catch (e) {
        this.pushLog("error", `暂停失败: ${e}`, task.taskId);
        tracer.log({ layer: "FE-ACTION", fn: "engine:pause", msg: "暂停失败", data: { error: String(e) }, scope: "pause-collection" });
        task.pausing = false;
      }
    },

    async resume(taskId?: string) {
      const task = taskId ? this.tasks[taskId] : this.activeTask;
      if (!task || (!task.pausing && task.state !== "paused")) return;
      task.pausing = false;
      this.pushLog("info", "继续采集 ...", task.taskId);
      tracer.startScope("resume-collection");
      tracer.log({ layer: "FE-ACTION", fn: "engine:resume", msg: "用户点击继续", scope: "resume-collection" });
      try {
        await api.resume(task.taskId);
      } catch (e) {
        this.pushLog("error", `继续失败: ${e}`, task.taskId);
        tracer.log({ layer: "FE-ACTION", fn: "engine:resume", msg: "继续失败", data: { error: String(e) }, scope: "resume-collection" });
      }
    },

    finishStop(taskId: string) {
      const task = this.tasks[taskId];
      if (!task) return;
      task.stopping = false;
      task.pausing = false;
      task.running = false;
      task.seamlessMode = false;
      if (task.state === "running" || task.state === "waiting" || task.state === "paused") {
        task.state = "stopped";
      }
      task.pendingAction = null;
      tracer.endScope("stop-collection");
      tracer.endScope("start-collection");
      tracer.endScope("pause-collection");
      tracer.endScope("resume-collection");
      this.loadResults(task.platform);
    },

    async ack(payload = "", taskId?: string) {
      const task = taskId ? this.tasks[taskId] : this.activeTask;
      await api.ack(payload, task?.taskId);
      if (!task) return;
      task.pendingAction = null;
      if (task.running) task.state = "running";
    },

    // ── 结果 ─────────────────────────────────────────────────────────────
    async loadResults(platform?: string, date?: string) {
      const target = platform || this.params.site;
      try {
        tracer.startScope("load-results");
        tracer.log({ layer: "FE-API", fn: "engine:loadResults", msg: "加载岗位列表", scope: "load-results", data: {
          platform: target,
          date: date ?? "(latest)",
        }});
        const r = await api.getResults(date, undefined, target);
        const jobs: Job[] = (r.jobs || []).map((j: any) => {
          if (j.salary && (j.salaryMin == null || j.salaryMax == null)) {
            const parsed = parseSalary(j.salary);
            if (parsed) {
              j.salaryMin = parsed[0];
              j.salaryMax = parsed[1];
            }
          }
          return j as Job;
        });
        const task = this.taskFor(target);
        if (task) {
          task.jobs = jobs;
          task.resultFiles = r.files || [];
          task.currentFile = r.file;
        } else {
          this.detachedResults[target] = {
            jobs,
            resultFiles: r.files || [],
            currentFile: r.file,
          };
        }
        tracer.log({ layer: "FE-API", fn: "engine:loadResults", msg: "加载成功", scope: "load-results", data: {
          platform: target,
          jobs_count: jobs.length,
          current_file: r.file,
          files_count: r.files?.length,
        }});
        tracer.endScope("load-results");
      } catch (e) {
        this.pushLog("error", `加载结果失败: ${e}`, this.taskFor(target)?.taskId);
        tracer.log({ layer: "FE-API", fn: "engine:loadResults", msg: "加载失败", data: { error: String(e) }, scope: "load-results" });
        tracer.endScope("load-results");
      }
    },

    // ── 异常重试（只重跑失败段） ─────────────────────────────────────────
    /** 事件里没带失败段时补问一次；老后端没这个字段就保持 null。 */
    async fetchFailedStage(taskId: string) {
      try {
        const s = await api.getStatus(taskId);
        const stage = normalizeFailedStage(s.failed_stage);
        if (!stage) return;
        const task = this.tasks[taskId];
        if (task && task.state === "error") task.failedStage = stage;
      } catch {
        /* 老后端没有这个字段：重试按钮退化成「重试整条」 */
      }
    },

    /**
     * 异常标签的「重试」。
     *
     * - collect / 没有失败段 → 重跑整条（start）
     * - screen → 只调 /api/ai/screen（force，别复用失败缓存）
     * - fill   → 只调 /api/ai/fill，产物一条不动
     */
    async retryStage() {
      const task = this.activeTask;
      if (!task) return;
      const stage = task.failedStage;
      const platform = task.platform;
      const file = task.currentFile || "";

      if (!stage || stage === "collect") {
        this.pushLog(
          "info",
          stage ? "重试整条任务（采集段失败）" : "后端未提供失败段，重试整条任务",
          task.taskId,
        );
        if (platform !== this.params.site) this.selectPlatform(platform);
        await this.start();
        return;
      }

      this._startError = "";
      try {
        if (stage === "screen") {
          this.pushLog("info", "只重跑 AI 筛选，不重新采集 ...", task.taskId);
          const r = await api.aiScreen({
            file: file || undefined,
            platform,
            force: true,
          });
          if (!r.ok) throw new Error(r.error || "筛选失败");
          task.state = "done";
          task.running = false;
          task.errorMsg = "";
          task.failedStage = null;
          this.pushLog(
            "info",
            `AI 筛选重试完成，共 ${r.items?.length ?? 0} 条`,
            task.taskId,
          );
          return;
        }

        this.pushLog("info", "只重跑批量填充，不重新采集 / 筛选 ...", task.taskId);
        const r = await api.aiFill({
          file: file || undefined,
          platform,
          browser_type: this.params.browser_type,
        });
        if (!r.ok || !r.task_id) {
          throw new Error(r.error || "填充任务未启动");
        }
        this.pushLog(
          "info",
          `已开始重试填充，共 ${r.total ?? 0} 条`,
          task.taskId,
        );
        this.watchFill(task.taskId, r.task_id);
      } catch (e) {
        task.errorMsg = String(e);
        this.pushLog("error", `重试失败: ${e}`, task.taskId);
      }
    },

    /** 填充是独立线程，不在 WS 状态流里；轮询到底并把结论写回任务。 */
    watchFill(taskId: string, fillTaskId: string) {
      let seen = 0;
      const poll = async () => {
        const task = this.tasks[taskId];
        if (!task) return;
        try {
          const s = await api.aiFillStatus(fillTaskId);
          const lines = s.log || [];
          for (let i = seen; i < lines.length; i++) {
            this.pushLog("info", String(lines[i]), taskId);
          }
          seen = lines.length;
          if (s.running || !s.finished) {
            setTimeout(poll, 1500);
            return;
          }
          if (s.error) {
            task.state = "error";
            task.running = false;
            task.errorMsg = String(s.error);
            task.failedStage = "fill";
            this.pushLog("error", `填充重试失败: ${s.error}`, taskId);
            return;
          }
          const okCount = typeof s.ok === "number" ? s.ok : s.done;
          task.state = s.failed ? "error" : "done";
          task.running = false;
          task.errorMsg = s.failed ? `填充失败 ${s.failed} 条` : "";
          task.failedStage = s.failed ? "fill" : null;
          this.pushLog(
            s.failed ? "warn" : "info",
            `填充重试结束：成功 ${okCount} / 失败 ${s.failed}`,
            taskId,
          );
          this.loadResults(task.platform);
        } catch (e) {
          this.pushLog("warn", `读取填充进度失败，稍后重试: ${e}`, taskId);
          setTimeout(poll, 3000);
        }
      };
      setTimeout(poll, 1500);
    },

    // ── WebSocket ────────────────────────────────────────────────────────
    connectWs() {
      if (ws && (ws.readyState === WebSocket.OPEN || ws.readyState === WebSocket.CONNECTING))
        return;
      const proto = location.protocol === "https:" ? "wss" : "ws";
      ws = new WebSocket(`${proto}://${location.host}/ws`);
      ws.onopen = () => {
        this._wsConnected = true;
        tracer.log({ layer: "FE-WS", fn: "engine:connectWs", msg: "WebSocket 已连接", scope: this.anyRunning ? "start-collection" : undefined });
      };
      ws.onclose = () => {
        this._wsConnected = false;
        // 只要还有任一任务在跑（或后端报告有任务）就重连，不能只看当前任务
        if (this.anyRunning || this.config?.running) setTimeout(() => this.connectWs(), 1000);
      };
      ws.onmessage = (ev) => {
        const data = JSON.parse(ev.data);
        tracer.log({ layer: "FE-WS", fn: "engine:handleEvent", msg: `收到 WS 消息: ${data.type}`, data, scope: this.anyRunning ? "start-collection" : undefined });
        this.handleEvent(data);
      };
    },

    /** 事件按 task_id 路由，绝不写进「当前任务」。 */
    handleEvent(ev: any) {
      // 邮件批量发送的进度事件也带 task_id，但**不是采集任务**：没有 platform、
      // 没有 running 状态，也不会自己结束。以前按 task_id 一律 ensureTask，
      // 结果是每批邮件多出一个永不 running 的幽灵任务：任务数 >1 会把 multiTask
      // 翻成 true（日志 scope 跟着变），标签栏也会多一格点不动的空任务。
      if (ev.type === "email-send") return;
      const taskId: string = ev.task_id || this.activeTaskId || "";
      if (!taskId) return;
      // 没有 platform 的事件不是采集事件（采集事件一定带 platform，见
      // server/session.py:211），别为它造任务。
      if (!this.tasks[taskId] && !ev.platform) return;
      const task = this.tasks[taskId]
        ?? this.ensureTask(taskId, ev.platform || this.params.site);

      switch (ev.type) {
        case "log":
          this.pushLog(ev.level || "info", ev.msg ?? "", task.taskId);
          if (ev.level === "error") {
            tracer.log({ layer: "FE-ACTION", fn: "engine:handleEvent", msg: "引擎日志错误", data: { msg: ev.msg }, scope: this.anyRunning ? "start-collection" : undefined });
          }
          break;
        case "progress":
          task.progress = {
            done: ev.done ?? 0,
            total: ev.total ?? task.progress.total,
            stats: ev.stats ?? {},
          };
          break;
        case "status":
          task.state = ev.state as EngineState;
          tracer.log({ layer: "FE-ACTION", fn: "engine:handleEvent", msg: `状态变更: ${ev.state}`, data: { detail: ev.detail }, scope: this.anyRunning ? "start-collection" : undefined });
          if (ev.state === "running" || ev.state === "paused" || ev.state === "waiting") {
            task.running = true;
            // 重新跑起来了：上一次的失败段不再算数
            if (ev.state === "running") task.failedStage = null;
          }
          if (ev.state === "done" || ev.state === "stopped") {
            task.running = false;
            task.stopping = false;
            task.pausing = false;
            task.seamlessMode = false;
            task.failedStage = null;
            this.loadResults(task.platform);
            if (ev.state === "done") {
              sound.play("done");
              try { (window as any).pywebview?.api?.flash_taskbar?.(3); } catch { /* 静默 */ }
            }
          }
          if (ev.state === "error") {
            const wasStopping = task.stopping;
            task.running = false;
            task.stopping = false;
            task.pausing = false;
            task.seamlessMode = false;
            if (wasStopping || String(ev.detail ?? "").includes("被停止")) {
              // 用户主动停的不算「异常」，不该给重试按钮
              task.state = "stopped";
              task.failedStage = null;
            } else {
              // 后端 A5 会下发 failed_stage；事件里没带就去 /api/status 问一次
              const stage = normalizeFailedStage(
                ev.failed_stage ?? ev.failedStage,
              );
              if (stage) task.failedStage = stage;
              else void this.fetchFailedStage(task.taskId);
            }
            task.errorMsg = String(ev.detail ?? "");
            this.loadResults(task.platform);
            sound.play("error");
            try { (window as any).pywebview?.api?.flash_taskbar?.(8); } catch { /* 静默 */ }
          }
          if (ev.state === "paused") {
            task.pausing = false;
          }
          break;
        case "need_action":
          task.pendingAction = { reason: ev.reason, kind: ev.kind || "confirm" };
          task.state = "waiting";
          sound.play("alert");
          try { (window as any).pywebview?.api?.flash_taskbar?.(6); } catch { /* 静默 */ }
          tracer.log({ layer: "FE-ACTION", fn: "engine:handleEvent", msg: "需要用户操作", data: { reason: ev.reason, kind: ev.kind }, scope: this.anyRunning ? "start-collection" : undefined });
          break;
        case "seamless_mode":
          task.seamlessMode = ev.enabled;
          break;
      }
    },
  },
});
