# 错题本里的坑，能自动检查的都要变成护栏

## 背景

`LESSONS.md` 记了几十条踩过的坑，但「记下来」和「不再犯」是两件事。2026-12-11 的
桌面端 UI 体检里，同一类问题在两天内重复出现：

- 公开仓库里两次混进真实招聘者信息（先截图，后文档）；
- 同一个「平台参数直接拼目录」的写法，前端传错、后端建垃圾目录；
- 测试自己在隔离环境里必红 13 条，任何人照 `AGENTS.md` 复核都会得到错误结论；
- `unittest discover` + `test_update_api` 的 `os._exit` 让全量跑「看起来跑完了」，实际少跑几百条。

这些都是**机器能判的**，靠人记笔记不可靠。

## 决策

每记一条坑，先问「能不能让机器判」，按三档处理：

| 能自动判 | 落成护栏（测试/脚本），并在 `LESSONS.md` 该条后标 `【护栏】` |
| 只能人工看 | 写进 `docs/review-checklist.md` 或该坑的「以后怎么做」，标 `【人工】` |
| 环境/个人问题 | 不进仓库，记在 Alma 的记忆里（项目坑归项目，机器坑归机器） |

**约束**：护栏必须按**行为**断言，不能绑某一种实现写法（2026-12-11 就因为绑死
`currentStep === N ... emit` 的形状返工过一次）；加护栏的 PR 不许带红条进主干。

## 已落地的护栏

| 坑 | 护栏 | 位置 |
|---|---|---|
| 公开文档里出现真实邮箱 | 扫描 git 跟踪的文档类文件，只放行 example.com 等假域名 + 显式白名单 | `tests/test_no_real_pii.py`、`tests/pii_allowlist.txt` |
| `/api/results` 拿任意字符串当平台，建出垃圾目录、还能目录穿越 | 未知平台 400 **且 `get_config` 一次都不许调用**；`../../` 400；已知平台正常透传 | `tests/test_results_platform_guard.py` |
| 岗位页切文件把文件名当平台名 | `ResultTable.onFileChange` 必须把当前平台放第一个参数 | `tests/test_ui_wiring_guards.py` |
| 切平台后岗位页不重载 | `ResultTable` 必须 watch `engine.params.site` | 同上 |
| `email-send` 事件造幽灵任务 | `handleEvent` 必须在 `ensureTask` 之前短路 | 同上 |
| 引导把控制条切到别的页 | 该步声明的 `page` 必须是 operation；`syncPage` / `onTourTab` 映射必须对得上 | 同上 |
| `unittest discover` 中文路径不可用 + `test_update_api` 杀进程 | 统一的跑法：glob 模块名，自杀模块放子进程 | `scripts/run_tests.py` |
| 隔离环境下路径类用例必红 | 用例内清 `BOSS_*` 再断言默认路径 | `tests/test_paths.py` 等（`7ec8743`） |

## 只能人工看的（留在这里当检查项）

- **截图 PII**：图片没法可靠地自动判（要 OCR）。规矩是截图前先设
  `BOSS_DATA_DIR` / `BOSS_APPDATA_DIR`，用 `张三` / `zhangsan@example.com` / `演示公司`；
  提交前逐张看。
- **「全部是假数据」这类结论**：写结论时必须同时写清怎么造的数据、哪个目录、哪条命令。
- **两套岗位表**（`components/ResultTable.vue` vs `components/ResultTable/`）：
  改之前先确认页面 import 的是哪一个。等决定「接回还是删除」后再谈自动检查。

## 后果

- 新增的坑如果只有 `【人工】` 没有 `【护栏】`，复盘时会被追问「为什么机器判不了」。
- 护栏红 = 挡住合并，不是「先合了再说」。
- 这套只覆盖「我们自己写错」的坑；平台/机场/进程权限那类环境问题不在此列。
