# 多平台并行：标签栏 + 每平台独立参数

## 背景

用户实际用起来卡在一句话上：**「没办法实现操作小红书，又同时操作 BOSS」**。

查完发现后端根本不是瓶颈：

| 层 | 现状 |
|---|---|
| `server/session.py::start` | 已经是「同一平台只允许一个任务，**不同平台可以并存**」 |
| 浏览器 | `profile_dir` 和 CDP 端口文件都带平台名（`.cdp_port_boss_chrome` / `.cdp_port_xhs_chrome`），物理隔离 |
| 界面 | **只有一个「当前任务」** |

问题全在界面这一层，而且比"不能并行"更糟：**BOSS 正在跑，切到小红书，界面显示「空闲 + 启动按钮」** ——
因为 `TaskTabs` 只在 `taskOrder.length > 1` 时渲染，切过去时小红书还没任务，
标签栏根本不出现，看到的就是一片空。用户会以为任务停了。

还有一个隐藏的不一致：**运行参数是全局一份**，存在 `config.yaml` 的 `start` 段，
`/api/start-params` 读写不分平台。于是「BOSS 填好 Agent/全国/50，切到小红书改成招聘/30，
再切回 BOSS」—— BOSS 那套参数已经被覆盖了。

## 决策

### 1. 浏览器式标签栏，一个平台一格

顶部标签栏常驻，每格是一个平台的完整视图（配置面板 + 日志 + 结果），
跟现在单任务界面完全一样，只是换了容器。

**只有「打开过的」平台才出现**，默认一格（上次用的平台）。点 `+` 加一格。
三个平台都在跑时最多三格，不会溢出，不做横向滚动逻辑。

> 曾经考虑过「分屏」（日志区一劈两半同时看两个）。**否掉了** ——
> 分屏是在解决错误的问题：用户真正的痛点是「不知道另一个还在跑」，
> 不是「看不见两个日志同时滚」。标签栏 + 格内进度数字就够，且不用重做配置面板。

### 2. 运行参数按平台存

`config.yaml` 的 `start` 段改成按平台分段：

```yaml
start:
  boss:   { count: 50, query: Agent开发, city_name: 全国, ... }
  xhs:    { count: 30, query: 招聘, keyword_search: true, ... }
  zhaopin: { ... }
```

`load_start_params(platform)` / `save_start_params(platform, body)` 带平台参数。
**旧格式（单段）读的时候按「最后用的平台」迁移一次**，不丢用户已填的值。

> 没有选「参数按任务存」（同一平台开两个不同条件的任务）。用户的用法是
> 「BOSS 一套、小红书一套」，不是「BOSS 搜 Agent + BOSS 搜 RAG」。
> 按任务存会让「配置面板改的是这次还是下次」变得模糊，得再加一组
> 「本次生效 / 永久保存」按钮 —— 不值得。

### 3. 平台下拉框留着，且会自动开标签

配置面板里的「平台」下拉框**保留**。在下拉框选一个还没打开的平台，
标签栏自动多一格并切过去。两个入口不打架：下拉框 = 另一种加标签的方式。

> 我原本建议删掉下拉框（标签栏就是平台切换器），用户要求留着。
> 保留的代价是要保证两边状态同步 —— 下拉框的值永远等于当前标签的平台，
> 不存在「标签是 BOSS 但下拉框选了小红书」。

### 4. 关标签的语义

| 情况 | 行为 |
|---|---|
| 关**空闲**的标签 | 直接关 |
| 关**运行中**的标签 | 弹确认「任务还在跑，关掉会停止」→ 确认后先停任务再关 |
| 关掉后参数 | **保留**。关标签只关界面，不是「忘掉配置」 |
| 任务跑完 | 标签**留着**，状态点变绿。要关得自己点 × |

### 5. 三条全局锁要按平台拆

查代码时发现的，比界面问题严重 —— **现在的锁全是全局的，不按平台分**：

| 位置 | 现状 | 后果 |
|---|---|---|
| `session.running` | `any(...)` 跨所有任务 | `api_ai_fill` 拿它判「采集在跑吗」→ BOSS 在采，小红书就填不了 |
| `_ai_fills` | 全局一个 dict | 同时只能跑一个填充任务 |
| `session.start` | 已经是 `running_for(platform)` | ✅ 这条本来就对 |

第一条就是用户报的「没法同时操作」的直接原因之一。改成：

- `session.running_for(platform)` 用在该用的地方，`running` 只留给「真的关心所有任务」的场景（比如退出前检查）
- `_ai_fills` 改成按平台存，`_fill_state(platform)` 取该平台的
- 采集与填充的互斥判断**只在同一平台内成立**（同一平台确实不该同时采集和填充，会抢浏览器）

### 6. 异常标签的重试 = 只重跑失败的那一段

标签状态是「异常」时，格内给「重试」按钮。**只重跑失败的环节，不重跑整条链路。**

`api_ai_fill` 现有的过滤条件 `status == "planned" and dispatch != "done"` 已经是这个语义 ——
采到的 28 条一条不动，只把 `dispatch == "failed"` 的那几条再填一遍。

**不能重跑整条的原因**：用户截图里失败的是「AI 填充」（采集已成功 28/28）。
重跑采集 = 再刷一遍 BOSS 页面，白费 3 分钟还多一次风控暴露。

所以「重试」的实现是：

1. 从任务状态里读出**失败发生在哪一段**（`collect` / `screen` / `fill`）
2. 只重跑那一段，前面的产物直接复用
3. 如果失败段是 `collect`（采集本身没成），那才是从头跑

> 任务状态要记「失败段」。现在 `TaskState` 只有 `errorMsg`，没有「哪一段失败」，
> 得加一个 `failedStage: 'collect' | 'screen' | 'fill' | null`。

## 后果

### 好的

- 切平台不再打断另一个任务，也不会误以为任务停了
- 两个平台各记各的参数，来回切不会互相覆盖
- 后端几乎不用动（`running_for(platform)` 本来就是按平台的）

### 代价

- `engine.ts` 里 `params` 从「一份」变成「按平台缓存」，`pickActiveTask` 那套
  「activeTaskId + params.site 双重判断」的兼容逻辑可以简化，但要小心别破坏现有测试
- 标签栏要处理「打开集合」的持久化（存 localStorage 还是 config，见待定）
- `TaskTabs.vue` 现有的「多任务时出现」逻辑整个换掉

### 待定（实现时定）

- 打开集合存哪：`localStorage` 还是 `config.yaml`。倾向 localStorage —— 这是界面偏好，不是业务配置
- 关标签时如果该平台有历史结果（`detachedResults`），要不要一起清

## 真窗口验收（2026-12-09）

不是无头浏览器，是真的 pywebview 窗口（CDP 截图，见 `docs/engineering/desktop-ui-verification.md`）：

| 截图 | 验证了什么 |
|---|---|
| `docs/screenshots/app-tabs-two.png` | 两格（BOSS / 小红书），默认只有打开过的平台 |
| `docs/screenshots/app-tabs-boss.png` | 切到 BOSS，标题变「BOSS 直聘助手」，参数面板换成 BOSS 那套（Chrome / 慢速 / 工作性质） |
| `docs/screenshots/app-tabs-three.png` | 点 `+` 加智联，三格并存，标题和参数跟着当前标签 |
| `docs/screenshots/app-tabs-add.png` | `+` 下拉只列未打开的平台（当时只剩智联） |
| `docs/screenshots/app-tabs-dark.png` | 深色模式，状态点/选中高亮正常 |
| `docs/screenshots/app-tabs-close.png` | 关到只剩一格，`×` 置灰（不能关光） |

实测交互：
- 切标签 → 标题 + 配置面板参数跟着变（参数按平台隔离生效）
- `+` 加平台 → 新格出现并切过去
- 关空闲标签 → 直接关；关运行中 → 弹确认（代码路径，需跑任务才触发）
- 关到只剩一个 → `×` 置灰

## 相关

- `webui/src/components/TaskTabs.vue` —— 现有标签栏，只在多任务时出现
- `webui/src/stores/engine.ts` —— `params` / `pickActiveTask` / `selectPlatform`
- `server/session.py::start` —— 后端并行约束（已支持）
- `server/app.py` 的 `/api/start-params` 三件 —— 要加平台维度
