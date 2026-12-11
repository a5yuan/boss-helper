# feat/ui-nav-layout 复核报告（Foxtrot）

日期：2026-12-11  
复核对象：`feat/ui-nav-layout` @ `e015cce`（已合并 legion/charlie、echo、delta）  
复核方式：独立 worktree `boss-helper-foxtrot` + 真 WebView2 窗口（CDP 9351）  
数据隔离：`BOSS_DATA_DIR=D:/tmp/bh-foxtrot/data`、`BOSS_APPDATA_DIR=D:/tmp/bh-foxtrot/appdata`，  
夹具只有张三 / `zhangsan@example.com` / 演示公司 / 后端工程师 N。产品代码零改动。

## 结论：打回

五条修复本身全部实测通过；打回原因是**公开仓库里新增了含真实招聘者信息的截图**，
以及测试口径两处会把复核人带进沟里。详见 C 组。

## A. 自动化

| 项 | 结果 | 证据 |
|---|---|---|
| A1 全量 unittest（排除 `test_update_api`） | **FAIL（环境口径）** | `Ran 866 tests` / `FAILED (failures=12, errors=1)`；13 条全部是 `test_paths`、`test_secrets_store`、`test_zhaopin` 的默认路径断言，例如 `'D:\tmp\bh-foxtrot\appdata\secrets.dat' != 'C:\Users\someone\AppData\Roaming\yunsun\secrets.dat'` |
| A1 单独 `tests.test_update_api` | PASS | `Ran 8 tests` / `OK` |
| A1 上述 13 条在去掉 `BOSS_*` 后复跑 | PASS | `tests.test_paths + tests.test_secrets_store + tests.test_zhaopin` → `Ran 68 tests` / `OK` |
| A2 `npm --prefix webui run build` | PASS | `vue-tsc --noEmit && vite build`，`173 modules transformed`，`built in 7.71s`，退出码 0 |
| A3 `scripts/ui_smoke.py --port 9351` | PASS | `10 passed / 0 failed`，逐条见 B 组 |

A1 解读：这不是 UI 分支引入的产品回归，而是测试套件假设“没有 `BOSS_*` 覆盖”。
按 AGENTS.md 的隔离铁律跑，就必然红 13 条。需要测试侧明确二选一：
断言里清掉 `BOSS_*`，或让这些用例接受覆盖值。否则任何照文档复核的人都会得到红色结论。

## B. 五条修复逐条验

| # | 检查 | 结果 | 实测证据 |
|---|---|---|---|
| B1 | 岗位页切第二个文件 | PASS | `{"site":"xhs","count":1,"file":"jobs_2026-12-11_09-00-00.json","urls":["/api/results?date=2026-12-11_09-00-00&platform=xhs"],"newDirs":[]}` |
| B2 | 使用引导控制条步骤 + 回退 | PASS | 步骤 6/7：`{"visible":true,"nav":"操作"}`；回退后：`{"nav":"操作","startVisible":true,"tour":"步骤 5 / 7 …🚀 一键启动助手…"}` |
| B3 | 切平台自动加载 | PASS | `{"site":"xhs","count":2,"file":"jobs_2026-12-11_10-00-00.json"}`；切前 boss `count=3`，未点刷新 |
| B4 | email-send dry-run 不造任务 | PASS | `{"before":0,"after":0,"tasks":{}}`，`email_response.ok=true`；未出现 `multiTask` |
| B5 | 矮窗口表头 sticky | PASS | 1100×680、40 行：`scrollTop=1322.67`、`scrollHeight=1725`、`clientHeight=403`；滚到底后 `theadTop=260.5417`，`containerTop=260.5417`，`containerBottom=663.333`，表头仍在容器内 |
| B6 | `/api/results` 平台护栏 | PASS | `platform=2026-12-10 → 400`；`platform=..%2F.. → 400`；`platform=boss → 200` |

B6 目录核对：`$BOSS_DATA_DIR/output` 只有 `boss/ fake/ xhs/ zhaopin/`，没有日期或文件名垃圾目录。
`zhaopin` 是空态检查切平台时正常创建；`fake` 是单测用的隐藏适配器目录。

B4 备注：首次跑 smoke 时 `email-send-no-task` 为 FAIL，原因是我的夹具岗位没有
`contacts.email`，API 返回 `{"ok":false,"error":"没有可发送的岗位","skipped":[{"reason":"no_recipient"}]}`。
补上 `contacts.email` 后通过。脚本本身没有错，但 Delta 的夹具文档没写这个必需字段，见 C2。

截图：

- `docs/screenshots/ui-audit-2026-12-11-foxtrot/b5-sticky-1100x680.png`
- `docs/screenshots/ui-audit-2026-12-11-foxtrot/b2-tour-step6-and-back.png`

## C. 报告与证据核对

### C1 三份审计报告与实测的一致性

| 报告 | 核对结果 |
|---|---|
| `ui-audit-2026-12-11-webui.md` | 五条修复的代码路径与实测一致；B1/B2/B3/B5 都能复现“修复后 PASS”。但报告开头“全部验证……只有假数据（张三 / zhangsan@example.com / 演示公司）”与仓库里的截图不符，见 C3 |
| `ui-audit-2026-12-11-api.md` | platform 白名单、400/200 行为、email-send 事件补 `platform` 与实测一致；报告自述的 855 tests OK 在本分支变为 866 tests，差异来自后续合并，不是矛盾 |
| `ui-audit-2026-12-11-smoke.md` | 10 条检查名、断言与实跑一致；合并后 `10/10 PASS` 成立。但“夹具只需两个 jobs_*.json”不完整，email-send 检查还要求岗位带 `contacts.email` |

### C2 “说了但没做 / 做了但没说”

- **说了但没做**：webui 报告声称截图全部是假数据；实际 `docs/screenshots/review-xhs-*.png`
  含真实招聘帖、公司名与邮箱（已脱敏：`h***@***.com`），不是张三/演示公司。
- **说了但没做**：smoke 报告只描述两套 `jobs_*.json` 夹具，没写 email-send 用例要求
  `contacts.email`；照文档造数据会让第 9 条误报 FAIL。
- **做了但没说**：`webui/src/components/ResultTable/`（`ResultTable.vue` + `JobTable.vue`）
  整套新表格没有被任何页面引用，岗位页仍用旧的 `webui/src/components/ResultTable.vue`。
  旧的也补了 `#result-table-panel` 和 sticky 表头，所以功能 PASS；但这套 700+ 行死代码
  应在本分支说明保留原因或删除，避免下一轮改错文件。

### C3 截图 PII（打回项）

`docs/screenshots/review-xhs-mail-only.png` 实看包含：

- 真实招聘帖标题与公司名（“杭州AI团队招人 | FDE技术 (Agent方向)”等）
- 真实联系邮箱（已脱敏：`h***@***.com`）
- 真实岗位描述与招聘者信息

同批 `review-xhs-old-22.png`、`review-xhs-old-22-all.png` 也是同一批复核页截图。
这违反 AGENTS.md「测试数据隔离（硬约束）」和本次复核清单 C 组。

### C4 回归抽查

| 页面 | 结果 | 证据 |
|---|---|---|
| 五页导航 | PASS | smoke `page-operation/jobs/review/stats/settings` 全 PASS |
| 复核页列表/详情 | PASS | 40 条列表；点第一条后详情出现“职位描述 / 招聘者 张三 / 岗位ID: boss-big-1” |
| 统计页图表 | PASS | `.stats-page` 内 2 个 SVG 图表正常渲染，无错误条 |
| 设置页四个 tab | PASS | 依次点 `AI 模型 / 简历 / 提示词 / 邮件`，最终 `aria-current=page` 落在“邮件”，右侧为“发件账号 / 来源：未配置” |

截图：

- `docs/screenshots/ui-audit-2026-12-11-foxtrot/c-review-detail-fake.png`
- `docs/screenshots/ui-audit-2026-12-11-foxtrot/c-stats.png`
- `docs/screenshots/ui-audit-2026-12-11-foxtrot/c-settings-mail.png`

## 打回条目

1. **删除/替换含真实 PII 的截图**：`docs/screenshots/review-xhs-mail-only.png`、
   `review-xhs-old-22.png`、`review-xhs-old-22-all.png`，并用假数据重拍；
   同步修正 `ui-audit-2026-12-11-webui.md` 的“全部假数据”表述。  
   责任：该批截图由 `878f03e`（提交人 a5yuan）引入，需 lead 决定由谁重拍；
   若按三 agent 分工，归 **Echo**（webui 报告与截图链路）。
2. **补 smoke 夹具契约**：在 `ui-audit-2026-12-11-smoke.md` 或 `scripts/ui_smoke.py`
   注明 email-send 用例要求岗位含 `contacts.email`，或让脚本在缺字段时给出明确 skip。  
   责任：**Delta**。
3. **测试隔离口径**：`test_paths` / `test_secrets_store` / `test_zhaopin` 在
   `BOSS_DATA_DIR` / `BOSS_APPDATA_DIR` 存在时仍断言默认路径，导致隔离环境全量必红。
   二选一：用例内清环境变量，或断言覆盖值。  
   责任：**Delta**（测试基建）；不阻塞 UI 功能签收，但阻塞“按文档可复现的绿”。

## 复核环境备注

- 主 checkout 的 `feat/ui-nav-layout` 被占用，worktree 用 `--detach` 建在
  `../boss-helper-foxtrot`，未切分支、未改产品代码。
- 机器上已有用户/其他 agent 的 `run_gui.py` 实例持有全局单实例 mutex。
  按 lead 指示**未杀任何 python/pythonw 进程**，改用启动垫片
  `D:/tmp/bh-foxtrot/launch_gui.py` 只替换 `SingleInstance.acquire`，在其他端口起独立窗口。
- 真窗口用 prod 静态产物（`server/static`，A2 刚构建）+ CDP 9351；
  dev 模式的 Vite 未起来（全局 mutex 先行退出），不影响本轮行为验证。
