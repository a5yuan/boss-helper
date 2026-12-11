# webui 交互缺陷审计（2026-12-11）

审计对象：`feat/ui-nav-layout` 分支的 webui（五页导航 + 平台标签 + 复核页 + 统计页）。
执行者：Echo（legion/echo worktree）。全部验证在 **真 WebView2 窗口**（dev 模式 + CDP 9341）里做，
数据用 `BOSS_DATA_DIR=/d/tmp/bh-echo/data`、`BOSS_APPDATA_DIR=/d/tmp/bh-echo/appdata` 隔离，
里面只有假数据（张三 / zhangsan@example.com / 演示公司 / C:/Users/demo/...）。

## 结论总览

| # | 缺陷 | 结论 |
|---|---|---|
| 1 | 岗位页切文件把「文件名」当「平台名」 | **已复现，已修** |
| 2 | 使用引导第 5 步切错页 | **已复现，已修**（附带修好第 7 步目标不存在 + 气泡被顶出屏幕） |
| 3 | 切平台后岗位页不重载 | **已复现，已修**（顺带治了「首次进页面列表空」） |
| 4 | email-send WS 事件造幽灵任务 | **已复现，已修** |
| 5 | 岗位表竖向溢出 | **原症状未复现**（表体本来就能滚），但确认「滚动时表头丢失」并修好 |

---

## 1. 岗位页切文件把「文件名」当「平台名」

**现象（修复前）**
岗位页的「文件」下拉选 `jobs_2026-12-10.json` 后：列表条数**完全不变**（12 / 12 条），
下拉框回显也还是 `jobs_2026-12-11.json`，用户以为没生效；同时在输出目录里多出一个
`output/2026-12-10/` 空目录。

**根因**
`webui/src/components/ResultTable.vue:344`（改前）

```ts
engine.loadResults(v.replace("jobs_", "").replace(".json", ""));
```

而 `engine.loadResults(platform?, date?)`（`webui/src/stores/engine.ts:765`，改前）第一个参数是
platform。于是请求变成 `/api/results?platform=2026-12-10`：

- `server/app.py:292-298` 按 platform 解析输出目录 → 落到 `output/2026-12-10/`，里面没有 `jobs_*.json`
  → 返回 `{"jobs":[],"file":null,"files":[]}`；
- `load_config()`（`src/config.py:236-243`）对输出目录有 `os.makedirs(exist_ok=True)`
  → 真在磁盘上建了 `output/2026-12-10/` 垃圾目录；
- 结果被写进 `detachedResults["2026-12-10"]`，当前平台没变，所以界面「什么都没发生」。

**现场证据（真窗口里跑出来的）**

```
$ ls /d/tmp/bh-echo/data/output/          # 点过 2026-12-10 之后
2026-12-10   boss   xhs

$ curl "…:8849/api/results?platform=2026-12-10"
{"jobs":[],"file":null,"files":[]}
```

**修法**
`ResultTable.vue`：文件切换的日期按后端口径取「文件名去掉 `jobs_` 与 `.json` 的那一段」，
它正是 `/api/results` 的 `date` 要做**子串匹配**的内容（`server/app.py:302-306`
`if date in os.path.basename(f)`）。带后缀的文件（如 `jobs_2026-11-17_RAG_杭州.json`）也能精确命中。

```ts
function fileStem(name: string): string {
  return name.replace(/^jobs_/, "").replace(/\.json$/, "");
}
function onFileChange(v: string) {
  engine.loadResults(engine.params.site, fileStem(v));
}
```

**修复后同口径证据**

```
jobs: 5   currentFile: jobs_2026-12-10.json   （列表里是「后端岗位1..5」）
$ ls /d/tmp/bh-echo/data/output/
boss   xhs        # 不再多出日期目录
```

截图：`docs/screenshots/ui-result-file-switch.png`（`5 / 5 条` + 下拉回显 `jobs_2026-12-10.json`）。

**存疑**：文件名带后缀且同一天有多个文件时，`date` 子串匹配仍可能匹配到同一天的另一个文件
（后端只取第一个命中）。目前 writer 一天一个文件（`src/storage/writer.py:19`），暂不处理；
要彻底消除得让后端支持「按文件名精确匹配」，属于 server 侧改动。

---

## 2. 使用引导第 5 步切错页

**现象（修复前）**
走到「步骤 6 / 7 运行控制与实时日志」时，底部导航跳到 **岗位页**，而该步的目标
`#control-bar-main` 在**操作页** → 聚光灯没有高亮，气泡被摆到左上角 (16, 24)。

**根因**
`webui/src/components/OnboardingTour.vue:243`（改前）只在 `currentStep === 5` 时
`emit("update:tab", "results")`，`App.vue:83` 把它映射成 jobs 页；但第 5/6 步
（`#control-bar-main`）的目标都在操作页。**从非操作页打开引导时，前几步也全都找不到目标。**

**现场证据（改前，真窗口）**

```js
{ tag: "步骤 6 / 7", navIndex: 1 /* 岗位 */, targetRect: {w: 0, h: 0, top: 0} }
```

截图：`docs/screenshots/ui-tour-step6-wrongpage.png`（文案讲「实时日志」，背景却是岗位表，
没有聚光灯、气泡贴在左上角）。

顺带发现：**第 7 步的 target `#result-table-panel` 在现用的 `components/ResultTable.vue`
里根本不存在**（只有没被引用的 `components/ResultTable/ResultTable.vue` 有），
改前实测 `target7Found: false`。

**修法**
- `TourStep` 增加 `page: "operation" | "jobs"`，每步声明目标所在页；
- 新增 `syncPage(stepIndex)`：切步 / 打开引导时都按该步的 `page` 发 `update:tab`
  （`logs` = 操作页，`results` = 岗位页，沿用 `App.vue` 的旧映射），回退也切回去；
- `watch(currentStep)` 里先切页再在 `nextTick + rAF` 量位置（切页前量到的是 `display:none` 的 0 矩形）；
- 给 `components/ResultTable.vue` 根节点补 `id="result-table-panel"`，让第 7 步有目标；
- 补一处气泡钳制：`top` / `bottom` 两种贴边放置也要把 top 夹回视口内
  （目标比气泡还高时——第 7 步的目标是整个岗位表——气泡会被顶出屏幕只剩一半。

**修复后同口径证据**

```js
{ tag: "步骤 6 / 7", navIndex: 0 /* 操作 */, targetRect: {w: 748, h: 49, top: 274} }
{ tag: "步骤 7 / 7", navIndex: 1 /* 岗位 */, targetH: 647, bubbleTop: 16, fullyVisible: true }
上一步: { tag: "步骤 6 / 7", navIndex: 0, targetW: 748 }      // 回退也会切回去
```

截图：`ui-tour-step6-fixed.png`、`ui-tour-step7-fixed.png`。

---

## 3. 切平台后岗位页不重载

**现象（修复前）**
BOSS 平台已加载 60 条，点顶部标签切到「小红书」→ 岗位页变成 `0 / 0 条`
（不是新平台的 3 条，也不是旧平台的 60 条）——**根本没有发请求**。刷新窗口后同理：
`params.site` 从 `""` 变成 `boss` 时没人补加载，列表一直空着，得手点「刷新」。

**根因**
`ResultTable.vue:84`（改前）只在 `onMounted` 且 `engine.jobs` 为空时加载一次；
`engine.selectPlatform`（`engine.ts:490`）只改参数、不开新请求。
复核页（`ReviewPage.vue`）/ 统计页（`StatsPage.vue`）都 watch 了平台，只有岗位页漏了。

**现场证据（改前，真窗口，直接调 store 与 UI 两条路一致）**

```js
loaded     = { site: "boss", jobs: 60 }
afterSwitch = { site: "xhs", jobs: 0, currentFile: null }   // 后端此时有 3 条
$ curl "…:8849/api/results?platform=xhs"  → 3 条
```

**修法**
`ResultTable.vue` 增加平台 watch（只在新旧不同且非空时发请求，避免与既有加载打架）：

```ts
watch(() => engine.params.site, (site, prev) => {
  if (!site || site === prev) return;
  void engine.loadResults(site);
});
```

**修复后证据**

```js
// 刷新窗口后（site 由 "" → "xhs"）
{ site: "xhs", jobs: 3, currentFile: "jobs_2026-12-11.json" }
// 顶部标签点 小红书（原 BOSS 60 条）
{ site: "xhs", jobs: 3, rows: 3 }     // DOM 里也是 3 行
```

---

## 4. email-send WS 事件造幽灵任务

**现象（修复前）**
收到一条 `{"type":"email-send","task_id":"email-…"}` 就在 `tasks` 里多出一个平台=当前平台的
任务，状态永远是 `idle`；任务数 >1 使 `multiTask` 变 true（日志 scope 跟着变）。

**根因**
`engine.ts:960`（改前）：任何带 `task_id` 的事件都 `ensureTask(taskId, ev.platform || params.site)`。
邮件批量事件由 `server/app.py:1710-1717` 发出，形状里**没有 platform、没有 state**，
它不是采集任务。

**现场证据（改前，真窗口注入事件）**

```js
// 只发一条 email-send
before: { tasks: [], multiTask: false }
after:  { tasks: ["email-abc123"], multiTask: false, ghostPlatform: "boss", ghostState: "idle" }

// 一条正常采集事件 + 一条 email-send
{ tasks: ["collect-1", "email-xyz"], multiTask: true }
```

**修法**
`handleEvent` 开头两条闸门：

```ts
if (ev.type === "email-send") return;                       // 不是采集任务
if (!this.tasks[taskId] && !ev.platform) return;             // 没 platform 的别造任务
```

采集事件一定带 platform（`server/session.py:200-205` 给每个事件补 `platform`，
`_snapshot_for` 也一样），所以正常采集行为不变。

**修复后证据**

```js
before: { tasks: [], multiTask: false }
after:  { tasks: ["collect-1"], multiTask: false }   // 两条 email-send 全部忽略
```

---

## 5. 岗位表竖向溢出

**原症状：未复现。**
在 1100×680（`min_size` 下限）的真窗口里塞 60 行，表体**本来就能竖向滚动**，最后一行可达：

```js
// 修复前
wrap: {scrollHeight: 543, clientHeight: 349}     // overflow-x-auto 的另一轴按规范变成 auto
w.scrollTop = 1e9 → {scrollTop: 2221, lastBottom: 663, viewportH: 680, lastVisible: true}
```

原因是根节点 `overflow-x-hidden` 让 flex item 的 `min-height:auto` 退化成 0，卡片能收缩，
表体自己就成了滚动容器。**所以「底部行够不到」这一条我没有证据，不改也算不上缺陷。**

不过同一口径的实测暴露了另一个真问题：滚动时**表头跑没了**（`theadTop: -1907`），
60 行滚到底只看得到数据看不到列名，就没法对上「哪列是哪列」。

**修法（低成本、不改行为）**
- 根节点：`card flex flex-col overflow-x-hidden` → `card flex flex-col min-h-0 flex-1 overflow-hidden`
  （显式表达「撑满、内滚」，不再依赖 `overflow-x-hidden` 的副作用）；
- 表体包裹层：`overflow-x-auto` → `flex-1 min-h-0 overflow-auto`（横竖都在这里滚）；
- `thead` 加 `sticky top-0 z-10`，滚动时表头钉住。

**修复后同口径证据**

```js
{ win: "1100x680", rows: 60, wrapH: 403, maxScroll: 2167, scrollTop: 2167,
  lastRowBottom: 663, viewport: 680, lastReachable: true,
  headerTop: 261, wrapTop: 261, headerSticky: true }
```

截图：`docs/screenshots/ui-table-overflow-short.png`（滚到底，第 60 行可见，表头钉住）。

---

## 回归验证（真窗口点过一遍）

| 页面 / 操作 | 结果 |
|---|---|
| 五页导航：操作 / 岗位 / 复核 / 分析统计 / 设置 | 全部切换正常，各自内容渲染（复核页 60 条 → 切 xhs 后 3 条；统计页正常出数） |
| 顶部平台标签 BOSS → 小红书 | 切换正常，岗位页跟随（60 → 3 行） |
| 岗位页筛选 chips / 列设置 / 刷新 / 导出 CSV | 渲染与交互正常 |
| 使用引导 1→7 步 + 上一步回退 | 每步切到目标所在页，聚光灯命中，气泡在视口内 |
| `npm --prefix webui run build`（含 `vue-tsc --noEmit`） | 通过（173 modules，16.1s） |

## 改动文件

- `webui/src/components/ResultTable.vue` — 文件切换按 (platform, date) 传参；平台 watch 重载；
  根节点补 `id` / `min-h-0 flex-1`；表体显式滚动 + sticky 表头。
- `webui/src/components/OnboardingTour.vue` — 每步带 `page`，切步/打开时先切页；`top` 放置的气泡做视口钳制。
- `webui/src/stores/engine.ts` — `handleEvent` 忽略 `email-send` 与无 platform 的事件，不造幽灵任务。

## 需要 Charlie（server 侧）跟进的点

1. **`/api/results` 的 date 是子串匹配**（`server/app.py:302`），同一天多个文件（带 tag 后缀）时
   无法精确选中某一个。前端现在传「文件名去掉 `jobs_/ .json`」最接近精确值，但真正的解法是
   后端支持按文件名（或给 `file=` 参数）取。
2. **`load_config()` 对任意 platform 值都 `os.makedirs`**（`src/config.py:236-243`）。
   前端传错一个字符串就能在输出目录里拉出垃圾目录；建议对 platform 做白名单校验
   （`platform_catalog()` 里有合法集合），非法值直接 400。
3. **假 config 被写成非法 YAML 的一次现场（未复现，供排查）**：测试用 `config.yaml` 在 GUI
   运行期间出现过尾部多出重复段的坏文件（`email:` 之后又出现 ` tag_sync: …` 等 boss 段尾键，
   解析报 `line 45, column 2 expected <block end>`）。之后用同样序列（启动 → 切平台 → 保存操作
   参数）未复现；`_atomic_write_config` 是 `tmp + os.replace`，看不出尾巴从哪来。
   怀疑是并发两个写者或旧文件残留，属于 config 写入路径，留给 server 侧查。

## 未做 / 存疑

- 第 5 条原症状未复现，只做了「表头钉住 + 滚动容器显式化」，**没有**为了对齐报告而编造修复前截图。
- 没有做深色主题下的引导/表格回归（浅色下已验）。
- 没有测「真实发送邮件」链路（需要真实 SMTP 凭据）：第 4 条用注入 WS 事件的方式复现与验证。
- 引导第 7 步的气泡与表头 sticky 在极小窗口（<680 高，低于 `min_size`）下未验证。
