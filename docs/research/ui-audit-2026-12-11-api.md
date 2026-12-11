# API 护栏与空态审计（2026-12-11）

范围：`server/` 与 `src/` 的接口护栏、email-send 事件、空态/错误态。
验证环境：独立数据目录 `BOSS_DATA_DIR=D:/tmp/bh-charlie/data`、
`BOSS_APPDATA_DIR=D:/tmp/bh-charlie/appdata`，假配置（张三 / `zhangsan@example.com`），
后端 `127.0.0.1:8872`。

## 1. `/api/results` 的 platform 参数护栏（已修）

### 现状（修前）

`GET /api/results?platform=<任意字符串>` 直接进 `get_config("chrome", platform=...)`，
`src/config.py:236` 把输出目录拼成 `output/{platform}` 并 `os.makedirs`。
后果：

- 前端把文件名主干当平台传（如 `jobs_2026-12-11_1000`）→ 在 `output/` 下建同名垃圾目录；
- 传 `../..` 时 `os.path.join(base, "../..")` 会逃出 `output/`（目录通常已存在，
  不报错，但随后 `glob` 读的是 `output` 的上级目录）——等于一个目录穿越读入口。

### 改法

- `server/app.py:164` `_known_adapter_names()`：遍历 `src.adapters` 下能实例化的适配器，
  **含 hidden**（`fake` 是测试用的真实平台，`platform_catalog()` 只下发可见平台）。
- `server/app.py:186` `_require_platform()`：名字不在注册表 → `HTTPException(400)`，
  detail 列出可见平台。
- `server/app.py:339` `api_results` 在调用 `get_config` **之前**做校验，所以未知值
  绝不会先落目录。
- 白名单用适配器注册表（与 `/api/platforms` 同源），**没用** `known_platforms()`——
  那个按 `output/` 已有子目录反推，恰好会把垃圾目录也认成合法平台。

`load_config` 本身未改严，CLI / 采集等旧调用方行为不变。

### curl 证据

```
$ curl "http://127.0.0.1:8872/api/results?platform=jobs_2026-12-11_10%2F30"
HTTP 400
{"detail":"未知平台: jobs_2026-12-11_10/30；可选: boss, xhs, zhaopin"}

$ curl "http://127.0.0.1:8872/api/results?platform=..%2F.."
HTTP 400
{"detail":"未知平台: ../..；可选: boss, xhs, zhaopin"}

$ curl -o /dev/null -w "%{http_code}" .../api/results?platform=boss    → 200
$ curl -o /dev/null -w "%{http_code}" .../api/results?platform=xhs     → 200
$ curl -o /dev/null -w "%{http_code}" .../api/results?platform=zhaopin → 200
$ curl -o /dev/null -w "%{http_code}" .../api/results?platform=fake    → 200  # 测试平台
$ curl .../api/results                     # 不传 platform，旧行为不变
HTTP 200 {"jobs":[],"file":null,"files":[]}
```

`$BOSS_DATA_DIR/output` 下只出现 `boss/ xhs/ zhaopin/ fake/`，没有 `jobs_*` 目录。

### 未做 / 存疑

- `output_dir` 查询参数仍接受任意路径（只 `glob` 不建目录，本次未动）。同为
  读入口，是否也要限制在主输出目录下，需要产品决策。
- 其他按 `platform` 取配置的端点未加护栏（它们同样会 `makedirs`）：
  `_ai_plan_path`（`server/app.py:784`，`/api/ai/plan`）、
  `/api/ai/screen`（`server/app.py:815`）、`_email_output_dir`（`server/app.py:1542`，
  `/api/email/send`）。`/api/email/send` 的 platform 来自前端选择器，风险较低；
  建议后续统一走 `_require_platform`。
- `/api/collect/start` 的 platform 经 `create_adapter` 校验（`_with_browser`），
  未知平台已返回 `ok:false`，但 `get_config` 在校验前还是可能建目录——属于同一
  类问题，本次未改。

## 2. email-send 事件补 platform（已修）

### 现状（修前）

`server/app.py` 的 `_run_email_batch` 每封进度事件只有 `type/task_id/index/total/job_id/ok/reason`。
前端 `engine.handleEvent` 缺 `platform` 时拿「当前选中平台」`ensureTask`，
若用户切换过平台就会造出幽灵任务。

### 改法

- `server/app.py:1761`：事件加 `"platform": state.get("platform") or DEFAULT_PLATFORM`，
  取自本批任务创建时的真实 `platform`（`EmailSendBody.platform`），不是 UI 当前选中值。
- `server/app.py:1856`：`/api/email/status` 同步返回 `platform`，前端恢复/对账不用猜。

### 验证（dry-run，WS 实测）

POST `/api/email/send`（`platform=xhs`，`dry_run=true`，1 条岗位）：

```
POST 200 {"ok":true,"task_id":"e7612453f","queued":1,"skipped":[]}

EMAIL_EVENTS [
  {
    "type": "email-send",
    "task_id": "e7612453f",
    "platform": "xhs",
    "index": 1,
    "total": 1,
    "job_id": "job-001",
    "ok": true,
    "reason": "ok"
  }
]
```

事件与 POST 返回的 `task_id` 一致；`platform` 与批次一致。

```
$ curl .../api/email/status?task_id=e7612453f
{"running":false,"total":1,"done":1,"sent":0,"failed":0,
 "results":[{"job_id":"job-001","ok":true,"reason":"ok"}],
 "dry_run":true,"platform":"xhs"}
```

### 未做 / 存疑

- 只校验了事件字段，没跑前端 `engine.handleEvent`（Echo 负责）；需要前端确认
  收到 `platform` 后不再用当前平台兜底。若前端仍优先用当前平台，需要改前端。

## 3. 接口空态 / 错误态审计（未改代码）

### 3.1 `/api/results` 无文件

```
$ curl .../api/results?platform=boss     # 目录存在但无 jobs_*.json
HTTP 200 {"jobs":[],"file":null,"files":[]}
```

- 风险：修护栏前，「没有数据」和「平台参数错」都是 200 + 空数组，前端无法区分。
- 现状：平台错现在是 400 + `detail`，两者可区分；但「该平台还没采集」和
  「采集了 0 条」仍然同为 200 空数组（设计上可接受）。
- 建议：前端对 400 展示后端 `detail`；不要把空数组合并进「平台错」的空态文案。

### 3.2 `/api/announcement`（前端死组件请求）

```
$ curl .../api/announcement
HTTP 404 {"detail":"Not Found"}
```

- `webui/src/components/AnnouncementPanel.vue:99` 调 `/api/announcement`；
  但 `AnnouncementPanel` 只被 `NotificationBell.vue` 引用，`NotificationBell`
  在 `webui/src` 里没有任何引用 → 整条链路是死组件。
- 结论：server 不需要补接口。若将来复活公告功能，再按接口契约加端点。
- 存疑：删除死组件归 Echo；本报告只确认现状。

### 3.3 `/api/stats` 某平台无事件

```
$ curl ".../api/stats?range=7d&platform=boss"
{"range":"7d","platform":"boss","granularity":"day","platforms":[],
 "buckets":[{"key":"2026-12-05",...,"submitted":0,"drafted":0,...,"by_platform":{}}, ...]}
```

- 无事件时返回完整桶序列（`range` 内每天一格），所有指标为 0，`platforms` 为空数组。
- 未知平台也**不报错**：`platform=nope` → 200，`"platform":"nope"`，全 0。
- 风险：前端把「未知平台」和「平台无数据」都画成空白图，用户会以为没投递。
  建议前端用 `/api/platforms` 的白名单校验，或后端对未知平台返回 400（另说，
  统计参数是纯读，不会落目录，优先级低）。

### 3.4 `/api/config` 读不到 / 读坏 config.yaml

```
$ cat config.yaml   # 故意写坏
output: [unclosed
  bad: : :

$ curl .../api/config
{"browser_path":"C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe",
 "profile_dir":"D:\\tmp\\bh-charlie\\data\\profiles\\chrome_profile",
 "output_dir":"D:\\tmp\\bh-charlie\\data\\output\\boss",
 "humanize":{},"running":false,
 "config_error":"ParserError: while parsing a flow sequence\n  in \"D:\\tmp\\bh-charlie\\data\\config.yaml\", line 1, column 9\n..."}
```

- 文件不存在：`config_error` 为 `null`（首次运行的正常情况）。
- 文件在但解析失败：`config_error` 是异常字符串，其余字段回落默认值。
- 风险：`/api/results`、`/api/stats` 等读同一份配置时**静默用默认值**，
  例如坏配置下 `/api/results?platform=boss` 仍 200 空数组，前端只看这个接口
  会把「配置坏了」当成「没数据」。需要前端在页面加载时读 `/api/config`
  的 `config_error` 并置顶提示（是否有这个消费点需 Echo 确认）。

## 给 Delta 的测试建议

（Delta 负责写，以下只列断言）

1. `test_app_platforms.py` 新增：`api_results(platform="jobs_2026-12-11_1000")` → 抛
   `HTTPException`，`status_code == 400`，`detail` 含可选平台列表。
2. 同文件：断言「未知 platform 不会建目录」——把 `output` 指向 `tmp_path`，
   调用后 `sorted(os.listdir(tmp_path))` 不含该未知名。
3. 同上：`platform="../.."` → 400（防目录穿越回归）。
4. `platform="fake"`（hidden 平台）仍 200，防止白名单漏掉隐藏适配器。
5. `test_email_*`：构造一条可 dry-run 的岗位（含简历 PDF），读 WS/事件队列，
   断言 `email-send` 事件的 `platform` 等于请求的 `platform`，且 `task_id`
   与 POST 返回值一致。
6. `/api/email/status` 在任务运行/结束后 `platform` 字段等于批次平台。
7. `/api/announcement` 返回 404（锁定「不为死组件补接口」的现状，删除组件时同步删）。

## 验证记录

- `D:/桌面/AI项目/boss-helper/.venv/Scripts/python.exe -m unittest discover -s tests -q`
  → `Ran 855 tests in 73.147s` / `OK`（pytest 未装在该 venv，用项目文档里的 unittest 命令）。
- 注意：测试进程有一次在 `test_update_api.TestApply.test_happy_path_spawns_updater_and_restarts`
  处异常退出（`os._exit(0)` 的 mock 与后台线程存在竞态），复跑正常。属于测试稳定性问题，
  建议 Delta 关注。
