# AGENTS.md — 路由表

本文件**不写规则**，只回答一个问题：**干这件事之前，先读哪份文档。**

读之前不要动手。读完之后，如果发现路由表里没有覆盖你当前的任务，先把该文档补上，再干活。

## 路由表

| 你要做的事 | 先读 | 读完的判定标准 |
|---|---|---|
| 改采集主流程 / 轮询 / 登录态 / 翻页 | `docs/subsystems/collector.md` | 能说清一次采集的完整生命周期和停止/暂停边界 |
| 改 CDP 连接、标签页选择、超时、点击 | `docs/subsystems/browser-cdp.md` | 知道允许用哪些 CDP 命令，超时和断连怎么降级 |
| 改 FastAPI 接口 / Session / 启动器 / Vue 前端 | `docs/subsystems/server-api.md` | 知道单任务约束、事件流和 dev/prod 两种启动方式 |
| 改 `/review` 复核队列、投递状态、定位、招呼语 | `docs/subsystems/review-queue.md` | 知道 encryptJobId 与 securityId 的区别，以及状态机 |
| 改 AI 筛选 / 招呼语生成 / 批量投递 | `docs/subsystems/ai-pipeline.md` | 知道 screen / dispatch 两段边界、只填不发送的约束，以及 plan 文件结构 |
| 改投递统计 / 事件流 / `/stats` 页面 | `docs/subsystems/stats.md` + `GLOSSARY.md` + `docs/adr/` | 知道 `submitted` 与 `drafted` 的区别，以及事件流的不变量 |
| 改 AI 配置 / 密钥存储 / 模型选择 | `docs/subsystems/ai-credentials.md` + `docs/adr/0005-user-supplied-ai-credentials.md` | 知道三层优先级、key 永不回传前端、解不开按未配置处理 |
| 改简历路由 / 提示词加载 / 计划缓存键 | `docs/subsystems/ai-content-config.md` + `docs/adr/0007-configurable-resume-and-prompts.md` | 知道默认值必须在代码里、提示词指纹要进缓存键、简历只存路径 |
| 改聊天框输入 / 招呼语写入 | `docs/code-standards.md`（浏览器输入）+ `tests/test_input_policy.py` | 知道只能走 `chat_input.fill_chat_input`、必须失焦，且 lint 会拦 |
| 改多平台标签栏 / 并行任务 / 每平台参数 | `docs/adr/0013-multi-platform-parallel.md` + `docs/glossary.md`（平台标签 / 运行参数） | 知道标签是「一平台一格」、参数按平台分段、关标签不停别的任务也不清参数 |
| 改前端界面 / 要验证桌面端真实效果 | `docs/engineering/desktop-ui-verification.md` + `scripts/desktop_shot.py` | 知道无头浏览器测不出 WebView2 的缓存问题，且注入鼠标点不动，必须走 CDP 调试端口 |
| **跑 GUI 验证 / 截图 / 演示** | 下方「测试数据隔离」 | **必须先设 `BOSS_DATA_DIR` / `BOSS_APPDATA_DIR` 指向独立目录**，绝不能用真实 `%APPDATA%` 里的凭据和配置，否则会泄露到截图、被提交进公开仓库 |
| 写新代码 / 重构 | `docs/code-standards.md` | 命名、依赖方向、错误处理、验证要求已明确 |
| 改薪资解析 / 查重 / 投递状态等纯逻辑 | `docs/code-standards.md` + `tests/` | 先跑通现有测试，再补一条能覆盖改动的测试 |
| 审查代码或 PR | `docs/code-standards.md` + `docs/review-checklist.md` | 能逐条对照，而不是凭感觉 |
| 审查外部贡献者提交的 PR | `CODE_OF_CONDUCT.md`、`LICENSE`（额外规则**尚未编写**，首次收到外部 PR 时补 `docs/contributors.md`） | 知道 CLA / 测试 / 变更说明的要求 |
| 改邮件发送 / SMTP 凭据 / 发送闸门 | `docs/subsystems/email-send.md` | 知道三层凭据整层取一、闸门五条规则、失败不重试 |
| 改异常处理 / 吞不吞异常 | `docs/adr/0008-swallowed-exceptions-must-leave-a-trace.md` + `docs/code-standards.md`（错误处理） | 知道三类分法：不可见可吞、流程内可吞但收窄类型、会改变结论必须留痕 |
| 加平台 / 改投递通道（小红书·邮件） | `docs/adr/0009-xiaohongshu-email-channel.md` + `docs/research/xhs-recon-2026-12-08.md` | 知道采集走适配器、投递独立、发送前必须人工确认、邮箱命中率约 21% |
| 修 bug / 复现问题 | `docs/debugging.md` + 对应 `docs/subsystems/` | 能按文档给出本地复现步骤 |
| 加调试追踪 / 看调用链 | `.agents/skills/tracelink/SKILL.md` | 知道 span、scope、exporter 的接法 |
| 合规检查 / 术语审查 | `.agents/workflows/compliance-check.md`、`LEGAL.md`、`docs/zhipin-robots.md` | 知道禁用词和 0 目标请求的边界 |
| 发布 / 改版本号 / 打包 exe | `docs/release.md` | 知道版本号三处来源和发布前检查 |
| 改自动更新 / 校验哈希 / 换包重启 | `docs/subsystems/update.md` + `docs/release.md` + `docs/adr/0014-desktop-distribution.md` | 知道为什么不能自己换文件、sha256 从哪来、updater 怎么等进程退出和失败回退 |
| 了解产品用法 / 目录结构 | `README.md`、`使用说明.txt` | — |
| 不确定该读什么 | 本文件「兜底」 | — |

## 每晚复盘

每天把当天所有 commit 过一遍，产出写入 `LESSONS.md`。复盘关注三个场景：

1. 哪些修复之后又返工了
2. 哪些压根不该合并
3. 哪些验证做得太糙

提示词见 `prompts/nightly-review.md`。

## 测试数据隔离（硬约束）

**仓库是公开的**，截图 / 演示 / GUI 验证绝不能碰真实用户数据。

`src/app_paths.py` 提供两个环境变量覆盖，跑任何会读写配置或截图的验证前必须先设：

```bash
BOSS_DATA_DIR=<临时目录>        # 覆盖 config.yaml / output / profiles / 城市缓存
BOSS_APPDATA_DIR=<临时目录>     # 覆盖 secrets.dat / 简历 / 附件
```

不设变量时行为完全不变（回到真实 `%APPDATA%` 和项目目录）。

- 假数据里用 `zhangsan@example.com` / `张三` / `C:/Users/demo/...`，别用真实邮箱和真名。
- 曾经踩过的坑：agent 用真实配置跑 GUI 验证 → 真实发件邮箱和真名进了截图 → 提交到公开仓库；
  同时 GUI 写回 `start_params` 把用户 `config.yaml` 的 email / ai 段冲掉了。两件事都发生过。

## 兜底

- 找不到对应文档：**先写文档，再写代码**。空缺本身就是问题。
- 两份文档冲突：以 `docs/code-standards.md` 为准，并提 issue 修正另一份。
- `LESSONS.md` 与 `docs/` 冲突：`docs/` 是当前标准，`LESSONS.md` 是历史证据；若冲突说明某条教训尚未晋升，按 `docs/` 执行并记录原因。

## 文档地图

```
CLAUDE.md                        ← 入口，只有指针
AGENTS.md                        ← 本文件，路由
LESSONS.md                       ← 错题本（夜间复盘追加）
docs/
  code-standards.md              ← 硬性标准
  review-checklist.md            ← 审查清单
  debugging.md                   ← 复现与定位
  release.md                     ← 发布与打包
  zhipin-robots.md               ← 目标站点 robots 快照（已有）
  subsystems/
    _template.md                 ← 新子系统文档模板
    collector.md                 ← 采集主流程
    browser-cdp.md               ← CDP 浏览器控制
    server-api.md                ← FastAPI / Session / GUI 启动器 / 前端
    review-queue.md              ← 复核队列与投递跟踪
    ai-pipeline.md               ← AI 筛选与招呼语
    email-send.md                ← 邮件发送（SMTP 凭据 / 闸门 / 发送记录）
    update.md                    ← 一键自动更新（检测 / 下载 / 校验 / 换包）
prompts/
  nightly-review.md              ← 夜间复盘提示词
tests/
  test_salary.py                 ← 薪资解析与区间匹配
  test_tracking.py               ← 投递状态库与 track_key
  test_writer.py                 ← 输出写入与查重口径
.agents/
  skills/tracelink/              ← TraceLink 追踪接入说明（已有）
  workflows/compliance-check.md  ← 合规术语扫描（已有）
```
