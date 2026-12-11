# 五页冒烟 / 交互契约护栏（Delta）

日期：2026-12-11  
分支：`legion/delta`（基于 `feat/ui-nav-layout`）  
范围：只新增 `scripts/ui_smoke.py`、`tests/test_ui_smoke.py`、
`tests/test_ui_wiring_guards.py`；未改 `webui/src`、`server/`、`src/`。

## 合并后复跑

Echo / Charlie 的修复合并进 `feat/ui-nav-layout` 后，本分支已快进到合并点，
并对着合并后的 8873 实例复跑：

```text
unittest tests.test_ui_wiring_guards    4/4 OK
ui_smoke.py                            10 passed / 0 failed
```

引导护栏改为行为断言：控制条步骤必须声明 `page: "operation"`，`syncPage`
必须把 jobs 映射成 `results`、其余映射成 `logs`，`App.onTourTab` 必须把
`results` 落到 jobs、`logs` 落到 operation。三处任一不一致都会红。

## 脚本用法

先按 AGENTS.md 准备隔离数据，**不要使用真实 `%APPDATA%`**：

```bash
export BOSS_DATA_DIR=/d/tmp/bh-delta/data
export BOSS_APPDATA_DIR=/d/tmp/bh-delta/appdata
```

目录里放两套假数据（张三 / `zhangsan@example.com`）：

```text
$BOSS_DATA_DIR/output/boss/jobs_2026-12-11_10-00-00.json   # 3 条
$BOSS_DATA_DIR/output/boss/jobs_2026-12-11_09-00-00.json   # 1 条
$BOSS_DATA_DIR/output/xhs/jobs_2026-12-11_10-00-00.json    # 2 条
$BOSS_DATA_DIR/output/xhs/jobs_2026-12-11_09-00-00.json    # 1 条
```

### 夹具契约（必需字段）

脚本只读夹具、不写夹具；下面任一字段缺失都会让检查失败，但那是夹具问题，
不是产品 bug。要让 10 条检查全绿，夹具必须满足：

- `$BOSS_DATA_DIR/output/{boss,xhs}` 下各有至少两个 `jobs_*.json`；
  脚本按文件名倒序取最新与第二个文件。
- 本报告使用的最新 boss 文件 3 条、最新 xhs 文件 2 条；第二个文件各 1 条。
  数量只影响数量断言，换数据时要同步改预期。
- 每条岗位都有唯一 `encrypt_job_id`，且 `platform` 与所在目录一致
  （`boss` / `xhs`）。切平台、切文件和 `job_ids` 定位都依赖它。
- **email-send 专用**：脚本取最新 xhs 文件的第一个岗位，该岗位必须有非空
  `contacts.email`，例如：

```json
{
  "encrypt_job_id": "xhs-job-1",
  "platform": "xhs",
  "contacts": {"email": "zhangsan@example.com"}
}
```

缺 `contacts.email` 时后端会返回
`{"ok":false,"error":"没有可发送的岗位"}`，`email-send-no-task` 会 FAIL。
其余字段（title / company 等）只影响展示，不参与这条断言。

起后端（worktree 没有 `.venv`，用主 checkout 的 Python）：

```powershell
$env:BOSS_DATA_DIR='D:/tmp/bh-delta/data'
$env:BOSS_APPDATA_DIR='D:/tmp/bh-delta/appdata'
Start-Process -FilePath 'D:/桌面/AI项目/boss-helper/.venv/Scripts/python.exe' `
  -ArgumentList @('-m','uvicorn','server.app:app','--host','127.0.0.1','--port','8874') `
  -WorkingDirectory 'D:/桌面/AI项目/boss-helper-delta' -WindowStyle Hidden
```

起 headless Chrome（CDP 9343）：

```powershell
& 'C:/Program Files/Google/Chrome/Application/chrome.exe' --headless=new `
  --remote-debugging-port=9343 --user-data-dir=D:/tmp/bh-delta/chrome-profile `
  --no-first-run --disable-gpu http://127.0.0.1:8874
```

跑冒烟：

```powershell
& 'D:/桌面/AI项目/boss-helper/.venv/Scripts/python.exe' scripts/ui_smoke.py `
  --port 9343 --base http://127.0.0.1:8874 --shots work/ui-smoke
```

脚本启动时会写入测试 profile 的 `localStorage`（跳过首次向导、标记风险已读、
打开 boss/xhs/zhaopin 三格），然后 reload。它不写配置、不碰真实输出目录。

## 检查表

| 检查 | 断言 | 修复前 |
|---|---|---|
| `page-operation` | 点「操作」，`#op-split-container` 可见 | PASS |
| `page-jobs` | 点「岗位」，`#result-table-panel` 可见 | FAIL |
| `page-review` | 点「复核」，`#review-page` 可见 | PASS |
| `page-stats` | 点「分析统计」，`.stats-page` 可见 | PASS |
| `page-settings` | 点「设置」，设置页标题与说明可见 | PASS |
| `platform-autoload-xhs` | 切到小红书后自动重载出 2 条与 xhs 最新文件 | FAIL |
| `file-switch-keeps-platform` | 切第二个文件仍用 `platform=xhs`、`date=…09-00-00`，且不新增目录 | FAIL |
| `onboarding-control-bar-visible` | 引导走到控制条步骤（界面「步骤 6 / 7」）时 `#control-bar-main` 可见 | FAIL |
| `email-send-no-task` | dry-run 发送后前端 `taskOrder` 数量不变 | FAIL |
| `empty-platform-state` | 切到无数据的智联招聘显示空态，不报错/白屏 | PASS |

## 修复前 FAIL 证据

实跑结果：`5 passed / 5 failed`，退出码 1。

```text
[FAIL] page-jobs = false
[FAIL] platform-autoload-xhs = {"site":"xhs","count":0,"file":null,
  "baseline":{"bossCount":3,"bossFile":"jobs_2026-12-11_10-00-00.json"}}
[FAIL] file-switch-keeps-platform = {"site":"xhs","count":2,
  "file":"jobs_2026-12-11_10-00-00.json",
  "urls":["/api/results?platform=2026-12-11_09-00-00"],
  "newDirs":["2026-12-11_09-00-00"]}
[FAIL] onboarding-control-bar-visible = {"visible":false,"page":"岗位",
  "tour":"步骤 6 / 7 …📊 运行控制与实时日志…"}
[FAIL] email-send-no-task = {"before":0,"after":1,
  "tasks":{"0":"e7bb70819"}}
```

解读：

- 岗位页仍挂旧 `components/ResultTable.vue`，根节点没有 `#result-table-panel`。
- 切平台后 `engine.params.site` 变了，但职位列表变成空表，没有加载 xhs 文件。
- 切文件把 `2026-12-11_09-00-00` 当成 `platform`；后端 `load_config` 真的在
  `output/` 下建了同名目录。
- 引导第 6 步（0-based index 5）发 `update:tab("results")`，App 映射到 jobs，
  控制条所在的 operation 页被 `v-show` 隐藏。
- `email-send` WS 事件被 `handleEvent` 当成采集事件 `ensureTask`，凭空多一个任务。

截图目录：`work/ui-smoke/`

```text
01-operation.png
02-jobs.png
03-review.png
04-stats.png
05-settings.png
```

`02-jobs.png` 同时是 `page-jobs` 失败证据：页面已有岗位列表，但没有
`#result-table-panel` 根节点。

## pytest 数字与 pending-merge 红条

命令（系统 `pytest.exe` 需要显式把仓库根放进 `PYTHONPATH`）：

```powershell
$env:PYTHONPATH='.'
pytest tests -q
```

结果：

```text
4 failed, 870 passed, 125 subtests passed in 64.83s
```

4 条红条全部来自 `tests/test_ui_wiring_guards.py`，是预期验收规格，不要改断言/删测试/加 skip：

| 红条 | 现状 | 修复归属 |
|---|---|---|
| `test_on_file_change_keeps_current_platform` | `ResultTable.onFileChange` 调 `loadResults(文件名日期)`，第一个参数被当 platform | Echo `legion/echo`；Charlie 的 `/api/results` 白名单是第二道闸 |
| `test_result_table_watches_platform` | `ResultTable` 只 `onMounted`，没有 `watch(engine.params.site)` | Echo |
| `test_handle_event_short_circuits_email_send` | `engine.handleEvent` 没有显式处理 `email-send`，先 `ensureTask` | Echo（前端忽略非采集事件）+ Charlie（事件补真实 platform） |
| `test_control_bar_step_stays_on_operation_page` | 控制条步骤发 `results`，App 映射到 jobs | Echo |

额外一条冒烟红条 `page-jobs` 也归 Echo：岗位页需要挂带
`#result-table-panel` 的新组合表，或给当前根节点补同一 id。它不是静态护栏
四条之一，但合并后必须变绿。

`tests/test_ui_smoke.py` 的 15 条纯逻辑测试在本分支全绿，不依赖浏览器/CDP。

## 已知局限

- headless Chrome ≠ WebView2：缓存、字体、窗口焦点差异测不出来；真窗口最终判定
  仍由 Echo / 复核完成。
- 原生 `confirm()` 点不了；本脚本不触发需要原生确认的路径。
- 冒烟依赖假数据文件名与平台数量；换数据时要同步改断言预期。
- 测试里 monkeypatch 了页面 `fetch` 记录 `/api/results` 参数；它只影响当前测试页，
  reload 后自动恢复。
