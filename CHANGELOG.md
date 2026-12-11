# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [0.4.0] - 2026-12-11

**主界面大改版：从「单页 + 平台标签」改成「左侧悬浮导航 + 分页」。** 功能拆成 5 个独立页，
两个原本另开标签的原生 HTML 页（复核、统计）重写成 Vue 整页。

### Added

- **左侧悬浮导航栏**（ADR-0018）：窄图标条，鼠标悬停滑出文字标签（60→184px）。5 个入口 —— 操作 / 岗位 / 复核 / 分析统计 + 设置（沉底）
- **5 个独立页面**：
  - **操作页** = 运行配置 + 开始助手 + 实时日志（原主界面三件套）
  - **岗位页** = 岗位列表（浏览 / 筛选 / 导出，复用 ResultTable）
  - **复核页** = AI 打分 + 填招呼语 + 发邮件（原 `server/review.html` 917 行重写成 Vue）
  - **分析统计页** = 投递量 / 成功率 / 热力图（原 `server/stats.html` 621 行重写成 Vue）
  - **设置页** = 模型 / 简历 / 提示词 / 邮件四组（原 SettingsDialog 弹窗转整页，四组内容抽成共享组件）
- **AI 一键安装指示**：README 快速开始顶部加一句「不想自己装？把这句话发给你的 AI 助手」，指到 Releases 页

### Changed

- **ControlBar 瘦身**：去掉 tab 切换、复核按钮、设置按钮（都移到左侧导航），只留运行控制
- **平台标签（BOSS / 小红书）保留在顶部**：切平台 = 整页数据换一套，跟导航正交

### Fixed

- **小红书登录入口跳到「下载 App」拦截页**：旧 `LOGIN_URL = /website-login` 已被小红书 302 到 `oia.xiaohongshu.com/oia`（无二维码），用户卡在那没法扫码。改指 `/explore`（未登录时自动弹微信/手机号扫码浮层）；`xhs_login.js` 探针新增识别 oia 拦截页，不再误判成「已登录」跳过扫码导致采集 0 条
- **config.yaml 被静默冲成只剩 start_params**：非原子写 + 并发读导致整段（ai/email/xhs）丢失，`auto_after_collect` 退回 off，自动填充流程整条不跑。改成原子写 + 解析失败拒绝覆盖
- **一键发送邮件「点了没反应」**：openBatchPanel 给 `<h3>` 赋 textContent 把角标 span 一起删了，下一句 null 抛异常（异常在 promise 里，静默）。标题文字单独放叶子 span，加护栏测试
- **`/api/results` 缺平台校验**：未知 platform 值会建目录、可目录穿越。加白名单校验（400），email-send 事件补 platform 字段
- **岗位页切文件 / 切平台不刷新**：切文件传 site+date、watch 平台重载、sticky 表头
- **图标白底 + 任务栏分组**：桌面快捷方式用白底 `yunsun-white.ico`；任务栏靠 AppUserModelID 分组（不再显示 Python 蟒蛇）；通知标题显示「云隼」不再是原始 ID
- **相对 profile 目录解析成绝对路径**：Edge 不认相对 `--user-data-dir`，会退回默认 profile，调试端口起不来

### Tests

- 新增 PII 扫描护栏（截图/夹具不能带真实招聘者信息）、平台护栏、统一跑测试入口
- 五页 CDP smoke（10 项）+ UI 接线护栏

## [0.3.0] - 2026-12-10

**⚠️ 破坏性变更：改名 + 数据目录迁移。** 应用与仓库由「BOSS 直聘助手」改名为「云隼 / yunsun」。

### Changed

- **改名云隼（YunSun）**：窗口标题、托盘标题、界面 header、引导、公告落款、HTML title、FastAPI title 全部换成「云隼」；header logo 从写死的「B」方块换成鹰喙品牌图标（`webui/src/assets/yunsun-icon.png`）
- **用户数据目录 `%APPDATA%\boss-helper` → `%APPDATA%\yunsun`**：首次启动**拷贝**旧目录内容（不是移动），旧目录永不删除；拷贝校验失败则回退旧目录继续跑，不丢数据。迁移由入口显式开关 `app_paths.APP_DIR_MIGRATION_ENABLED` 控制（默认关，避免跑测试时动真实目录）
- 仓库地址改为 `github.com/a5yuan/yunsun`；旧名 `a5yuan/boss-helper` 会 301 重定向，老版本自动更新不会断（实测 Releases API 仍返回）

### Fixed

- **exe 右键属性的版本号是空的**：`boss.spec` 里版本资源结构畸形（两个并列的 `StringFileInfo` + 缺 `VarFileInfo`）导致 Windows shell 读不出。改成一个 `StringFileInfo` 包中/英两个 `StringTable` + `VarFileInfo(Translation)`，现在右键属性正确显示 FileVersion / ProductName / Company / Description
- **打包版托盘不工作**：`boss.spec` 没把 `pystray` / `PIL` 打进 hiddenimports、`yunsun.ico` 没进 datas。补上后打包版托盘正常启动

### Changed（界面）

- **风险告知从恐吓式黄条改成半自动口径**（ADR-0017）：主界面不再放常驻黄条，改成右下角一行「使用边界与风险 · 了解详情」小胶囊，点开弹窗展示；文案先讲「半自动」——工具只采集/筛选/预填，投递发送由用户本人在复核页点按钮完成——再说风险低、可控
- 首次引导的卡片从「深色反色卡」改回跟主界面一致的浅色卡（原来深底 + 60% 白字看不清）；引导风险页保留强制勾选，内容换半自动口径

## [0.2.3] - 2026-12-10

### Fixed

- 测试用的假平台不再出现在用户能选的平台列表里：适配器加 `hidden` 标记，`platform_catalog()` 扫描时跳过；`_platform_label()` 改为目录查不到时直接从适配器取显示名，错误文案不会退化成英文 `fake`
- 预筛的实习信号补齐其他真实写法：`每周可实习 N 天`、`每周实习 N 天`、`能连续实习 N 个月`、`实习时间不少于 N 个月`、`实习可转正` 现在都能识别；「同时还招聘实习生」的限定写在命中点之后也能挡住（改为按整句判断，不只看前文）；同步修正 `exclude.py` 模块 docstring 里「JD 正文提到实习不算」的过期说明
- 预筛补上「标题没写实习、但实质是实习」的漏排：JD 正文命中实习周期（`实习周期不少于 N 个月`）、每周实习天数、`实习转正通道` 时按实习岗排除；同一句里写着「同时还招聘实习生岗位」的不误伤。顺带修掉「线下面试、线上**勿投**」被当成「可线上」而放过的问题
- 城市下拉里直辖市重复（北京、上海、天津、重庆各出现两次）且「全国」选项丢失：`city.json` 里直辖市有省级（`101010000`）和市级（`101010100`）两条同名记录，原来按 code 去重挡不住；现改为按 label 去重、同名保留市级编码，并在读取与刷新时都把「全国」补回首位（旧缓存无需手动清理）
- 智联投递前先查 `tracking.json`：状态为 `applied` 的岗位直接跳过（`skipped: already_applied`），不再只依赖会随列表刷新失效的页面字段；读 tracking 失败按未投处理并记日志
- `tracking.py` 的 `os.replace` 在 Windows 遇到读句柄占用时不再裸崩：清理临时文件并抛 `TrackingError`，接口返回 `{ok:false,error}`
- 采集在列表到底且连续无新卡片时不再死循环：连续 2 轮无新岗位触发刷新，最多刷新 2 次后正常结束，进度显示已处理数量
- 列表到底判定不再空等两次 14 秒：刷新后只等 `RELOAD_WAIT_TIMEOUT`（5s）就比对列表指纹（卡片数 + 首尾 job_id），首尾没变立即结束；有变化继续提取，最多仍刷新 2 次
- 小红书采集不再把求职者吐槽帖当岗位收（ADR-0012）：采集落盘前加「招聘帖闸门」，按「谁在说话」判（招募动作 + JD 骨架 vs 求职者自述），求职分高且不低于招聘分就判求职帖；排除项写 `rejected_*.json` 带原因和四项分数，不静默丢弃；AI 阶段再兜一次，复用同一条 `classify()`

### Added

- 一键自动更新（ADR-0014）：`src/update.py` 检查 GitHub Releases、下载并校验 SHA256、生成 updater 批处理；新增 `GET /api/update/check`、`POST /api/update/apply`、`GET /api/update/status`。主界面启动时静默检查，有新版本才在提示条位置出现，点「立即更新」显示下载进度，完成后自动换包重启。onedir 的 exe 在运行时被占用，进程无法覆盖自己，所以由批处理按 PID 等主进程退出后 `robocopy /MIR` 替换再重启，失败会拉回旧版本；源码模式、非 Windows、任务运行中一律拒绝。发布侧新增 `scripts/make_release.py` 生成 zip 与 `sha256.txt`，两者必须一起上传 assets；缺哈希时只提供手动下载，不给自动安装
- 用户数据搬出 exe 目录（ADR-0014）：新增 `src/app_paths.py` 作为唯一路径入口，打包模式 `config.yaml` / `output/` / `profiles/` / 城市缓存全部落 `%APPDATA%\boss-helper\`，为「替换整个文件夹」的一键自动更新铺路；源码模式仍用项目目录，开发习惯不变。`secrets.dat` / `resumes` / `attachments` 三处各自拼 `APPDATA` 的重复实现收敛到同一函数。首次以打包模式启动且 `%APPDATA%` 下没有数据时，自动复制旧 exe 目录的 `config.yaml` 与 `output/`；profile 动辄 GB，不阻塞启动去拷，只记日志提示重新登录
- 复核页发送能力（P5-a，ADR-0009）：新增 `src/email/routing.py`，把采集岗位翻译成邮件草稿——按关键词挑简历（标题 3 / 技能 2 / JD 1，平局走默认），简历 `.md` 换同名 `.pdf` 且必须文件存在，**没有 PDF 就判为不可发送，不拿 `.md` 顶替**；`GET /api/email/preview` 带 `file` + `job_id` + `platform` 时返回该岗位真实草稿，缺参数退回示例；`POST /api/email/send` 起后台线程逐封过闸门再发（`min_interval` 默认 60 秒，同步请求撑不住），单封失败不影响整批，`dry_run` 只过闸门；`GET /api/email/status` 查进度，`email-send` 事件走现有 WebSocket 转发；`load_email_config()` 新增 `mailbox_url`（qq / 163 / 126 / gmail 的网页版地址），前端发完信可跳转
- 邮件发送库层（P4，ADR-0009）：`src/email/guard.py` 发送闸门（收件人永久去重、同域每天 1 封、每日上限 10、最小间隔 60 秒）、`src/email/sender.py` SMTP 发信与 `output/email_sent.jsonl` 发送记录、`python -m src.email check/send/config` 自测入口。SMTP 凭据走三层优先级（环境变量 `BOSS_SMTP_*` > DPAPI 加密的 `secrets.dat` > `config.yaml`），整层取一；失败不自动重试；发送前默认交互确认；附件只带 1 个 PDF；发送记录带 `category`，收件人被服务器拒收（`recipient`）的地址按永久失败拒发，`network` / `unknown` 仍允许重试。本层不发真邮件，也不改前端
- 邮件草稿生成与复核页预览（P3，ADR-0009）：新增 `src/email/compose.py`，按笔记标题、关键词命中与简历文件名拼中文正文，附件只保留 1 个简历 PDF、视频一律走链接；模板默认值留在代码里（ADR-0007），`GET /api/email/preview` 返回示例草稿，复核页新增「邮件预览」弹窗。只生成不发送，SMTP 留到 P4
- 简历库与提示词可配置（ADR-0007）：新增 `src/ai/prompts.py`，默认提示词留在代码里、`prompts/*.md` 只做覆盖，保存时用 `string.Formatter().parse()` 校验占位符（缺 `{resume}` 或出现未知字段直接拒），`POST reset` 删文件回默认；计划缓存键从「采集文件+简历」扩成「采集文件+简历+提示词指纹+模型」，改一个字就重建
- 设置弹窗新增「简历」与「提示词」两组：简历列表可增删、改方向关键词、选默认，路径由系统文件对话框选取（PowerShell 子进程，避开 tkinter 跨线程崩溃与 GBK 输出乱码两处坑），失效路径标红但不阻止保存；提示词两段可编辑、改动半段才落盘、恢复默认要二次确认，校验失败按条列出
- 未配置 AI 时的顶部提示条（S5）：`GET /api/ai/config` 的 `source === "none"` 时，主界面顶栏下方挂一条「未配置 AI 模型，本次只采集不筛选　去配置」。点「去配置」直接开设置弹窗（复用同一个 `showSettings`），弹窗保存成功后重拉一次来源，提示条自动消失；可手动关闭且**不持久化**（下次启动仍提醒），采集运行中也照常显示。视觉复用公告条的条形样式——把色条 / 底色 / 图标 / 关闭按钮抽成共用外壳 `NoticeBar.vue`，`AnnouncementBar.vue` 一并改用，避免两处各写一份颜色
- 设置弹窗（S4）：顶栏齿轮 / 控制栏齿轮打开，六个字段（服务商、Base URL、API 密钥、模型、测试连接、隐私确认）。密钥永不回显，来源徽标区分「环境变量 / 加密存储 / `config.yaml`（明文，可一键迁移到加密存储）」；`/models` 拉不到时降级为手填；保存成功留在弹窗里并就地刷新徽标，不关窗
- 凭据三层优先级对用户可见（S5）：README 新增「配置自己的模型（可选）」一节（三种配法 + 环境变量 > 加密存储 > `config.yaml` 的优先级表 + 隐私说明 + `secrets.dat` 换机器解不开）；`使用说明.txt` 补一段非技术用户的操作路径（齿轮 → 选服务商 → 贴 key → 填模型 → 测试连接 → 保存）；`config.example.yaml` 的 `ai` 段注释改写成三层说明，并说明 key 可以留空（本地 Ollama 不需要）
- AI 凭据存储层（S1）：`src/utils/secrets_store.py` 用 ctypes 调 Windows DPAPI，加密写 `%APPDATA%\boss-helper\secrets.dat`（取不到 `APPDATA` 回退 `~/.config/boss-helper/`），原子写；文件损坏或换机器解不开一律按「未配置」处理，不抛异常。`load_ai_config()` 改为三层整层取一（环境变量 > 加密存储 > `config.yaml`），新增 `source` 字段；新增 `python -m src.ai config show|set|clear`，`show` 不打印 key
- AI 调用的错误拆成两类（S2）：`AuthError`（401/403，不重试）与 `RateLimitError`（429/5xx/连接失败，退避重试后抛），400 的报错带上模型名和 base_url；`ai_after_collect` 按三类降级——未配置静默跳过、鉴权失败中止、服务不可用降级，三种都不影响已写好的 `jobs_*.json`
- AI 配置的四个后端端点（S3）：`GET/PUT /api/ai/config`、`POST /api/ai/test`、`GET /api/ai/models`。`GET` 只回 `has_key` 不回 key；`PUT` 空 key 不覆盖、`clear_key` 才清空、未确认隐私返回 400；探活和拉列表失败都返回 HTTP 200 用 `error_type` 区分，不让前端弹全局错误
- AI 凭据改为使用者自带（ADR-0005）：三层优先级（环境变量 > DPAPI 加密的 `secrets.dat` > `config.yaml`）、设置弹窗、测试连接拉模型列表、未配置时降级为只采集、401 中止 / 429 重试。简历与提示词也将进界面（ADR-0007：简历只存路径不复制、提示词两段可编辑且默认值留在代码里、提示词指纹进计划缓存键；执行参数本轮不做）。设置界面收敛为六个字段（ADR-0006：不做协议 tab、不做多模型、不要名称/图标/高级）。**设置界面尚未实现，先落文档**（`docs/adr/0005-*`、`0006-*`、`docs/subsystems/ai-credentials.md`）
- 凭据存储层与三层解析落地（ADR-0005 的第一片）：新增 `src/utils/secrets_store.py`，ctypes 调 DPAPI（`CryptProtectData` / `CryptUnprotectData`，`CRYPTPROTECT_UI_FORBIDDEN`）把凭据加密写到 `%APPDATA%\boss-helper\secrets.dat`（取不到 `APPDATA` 回退 `~/.config/boss-helper/`），临时文件 + `os.replace` 原子写；文件坏了 / 换机器解不开 / JSON 坏了都返回 `{}` 按未配置处理，不把 DPAPI 错误码抛给调用方。`load_ai_config()` 改为三层优先级且**整层取一**（不跨层拼 `base_url` 和别家的 key），返回值新增 `source`（`env` / `secrets` / `file` / `none`）、`provider`、`ack_privacy`，原有字段与调用方都不动。新增 CLI `python -m src.ai config show|set|clear`，`show` 只说密钥「已配置 / 未配置」，永不回显密钥本身
- 主界面标题栏加「投递统计」按钮，新开标签进 `/stats`（统计页是独立页，不进 Vue 单页应用）
- 投递统计页 `/stats`（`server/stats.html`）：静态页，跟 `/review` 一个路子。顶部五个数字（草稿填写数、动作完成率、今日草稿、平均耗时、AI Token），时间区域今天/24小时/7天/30天/全部，平台单选。柱状图（左柱投递量、右柱采集岗位数）、折线图（每桶 token 合计）、日历热力图（按周排行）全部手写 SVG，不引图表库（ADR-0002）。空数据时保留坐标轴和网格只显示「暂无数据」；`drafted` 与 `submitted` 有图例且草稿用虚线描边区分，不只靠颜色（ADR-0003）。支持 `?range=7d&platform=boss` 直接进某个视图
- 投递统计页 `/stats` 与聚合接口 `GET /api/stats?range=today|24h|7d|30d|all&platform=all|boss|zhaopin`：顶部五个数字（草稿填写数、动作完成率、今日草稿、平均耗时、AI Token）、按区间分桶的柱状图数据、token 趋势数据、日历热力图。分桶在服务端做完，前端只画图；`today`/`24h` 按小时分桶，其余按天
- 历史事件回填脚本 `scripts/backfill_events.py`：从 42 个 `jobs_*.json` 生成 `collect` 事件、从 25 个 `ai_plan_*.json` 生成 `screen` 事件，重复跑不产生重复事件（去重键 `event + file`——`jobs_*.json` 是累积文件，用 `ts` 做键会重复）。投递类不回填：当时没记，编不出来
- 投递统计的五个写入点接上事件流：`run_apply` 写 `apply`（`submitted` / `drafted` / `skipped`）与 `send_message`，BOSS 填草稿走 `dispatch` 写 `drafted`（ADR-0003：草稿对方收不到，不计入已投递），`client._post` 写 `ai_call`（token 数从响应 `usage` 取，取不到留空不编），采集结束写 `collect`，`build_plan` 结束写 `screen`。事件写失败一律不影响主流程（单测验证）
- 投递事件流（`src/storage/events.py`）：按平台分文件的 append-only JSONL（`output/{platform}/events.jsonl`），`record()` 写入、`load()` 读取；`ts` 自动填到秒。写失败只记日志不抛异常（统计是旁路，不能拖垮投递），读取遇到坏行跳过并计数。旧的 `output/zhaopin/apply_audit.log` 可迁移进事件流，旧文件保留不删
- AI 筛选前加确定性预筛（`src/ai/exclude.py`）：命中「线下面试 / 现场面试 / 到场到岗面谈 / 面试地点」或标题明确是实习生的岗位直接判 `skip`，不调模型；线上面试、视频面试、可线下面试、实习证明、实习期薪资、带实习生、非实习等不计入。计划条目记录 `skip_reason` / `excluded_by` / `exclude_snippet`，规则调整后预筛结果不参与模型缓存
- 智联 JS 探针的真执行测试：`tests/js/` 用零依赖 DOM shim + `node --test` 跑 `src/js/zhaopin_*.js`，`tests/test_js_probes.py` 把结果并进 `python -m unittest`；没有 node 时跳过。新增探针必须有对应测试文件
- 投递能力契约（`delivery_mode`）：`prefill_chat`（BOSS，只填不发）/ `apply_then_chat`（智联，投递后进聊天发一条）/ `unsupported`；引擎 `src/ai/apply.py` 按能力分支，不按站点名分支。智联投递受 `apply.enabled`、`apply.send_message`、`apply.daily_limit` 三道闸控制（默认全关），投前查 `hasAppliedPosition`/`applyType` 幂等，成功后 tracking 记 `applied`，每次动作追加 `output/zhaopin/apply_audit.log`；新增只读体检 `python -m src.ai apply-check --site zhaopin --job-id <number>`。BOSS 行为不变
- 智联招聘（`zhaopin`）只读采集适配器：从 SSR `__INITIAL_STATE__.positionList` 读首屏 20 条与完整 JD，城市码实测 653 = 杭州；投递侧返回 `unsupported:`；`config.yaml` 支持 `zhaopin:` 平台段覆盖浏览器 / profile / 输出目录 / 端口文件
- `/api/ai/plan`、`/api/ai/screen`、`/api/ai/greeting`、`/api/ai/fill` 接受可选 `platform`，AI 计划按平台读写（`output/{platform}/ai_plan_*.json`）；复核页在非默认平台可用「AI 筛选」「AI 批量填」与招呼语编辑
- `/api/focus`、`/api/greet` 接受可选 `platform`（请求体）：复核页切到非默认平台后，「定位并沟通」「填招呼语」作用在该平台的浏览器上；不传时仍按岗位记录 / 默认平台。目标平台浏览器未启动时返回「<平台> 尚未启动，先跑一次采集」
- 平台目录 `GET /api/platforms`：从已注册适配器发现平台名与显示名；`/api/results` 支持 `platform`，`/api/tracking` 读写支持 `platform`
- 前端多任务视图：按平台分标签、每个任务独立的进度 / 日志 / 确认框；标签栏只在多任务时出现，单任务外观不变（**已被下方「标签栏常驻」取代**）
- 任务注册表（`server/session.py`）：同一平台只允许一个任务，不同平台可以同时采集；`/api/start` 支持 `platform` 别名
- WebSocket 事件流追加 `task_id`，连接建立时推送所有任务的快照；任务结束后保留 300 秒终态记录供前端收尾
- 进程级前台锁（`src/focus_lock.py`）：两个平台同时采集时，填招呼语、点「立即沟通」等需要真实窗口焦点的段串行执行；纯 CDP / JS 读取与点击不持锁
- 单条 `/ws` 连接转发所有平台的采集事件，每条事件带 `task_id`；连接建立时先推所有任务的 status / progress / need_action 快照
- AI 筛选与招呼语管线（`src/ai/`）：按简历给岗位打分、判定投递价值、按 JD 生成招呼语
- 简历库按岗位方向自动选择（`ai.resumes` + 关键词权重：标题 3 / 技能 2 / JD 1）
- 复核页集成：「AI 筛选」「AI 批量填」按钮，详情区显示分数/理由/不匹配点与可编辑招呼语
- 多平台标签栏常驻（ADR-0013）：原来标签栏只在任务数 > 1 时渲染，切到还没任务的平台时整条不出现，BOSS 在跑也看不见。改成一个平台一格、有就显示——格内是完整视图（配置 + 日志 + 结果），点哪格切哪格，**不打断别的任务**；只列「打开过的」平台（存 localStorage），点 `+` 或在下拉框选未打开平台都能加一格；四态状态点（运行中蓝·呼吸 / 已完成绿 / 异常红·扩散环 / 空闲灰），格内带进度数字与失败原因；关运行中标签先确认再停，关标签不清参数，跑完的标签留着
- 运行参数按平台分段存（`start.boss` / `start.xhs` / `start.zhaopin`）：原来全局一份，两个平台来回切会互相覆盖。旧格式（单段）读到时按最后用的平台迁移一次，不丢已填值
- 采集与填充的互斥改成按平台判断：`api_ai_fill` 用 `running_for(platform)` 而不是全局 `session.running`，BOSS 采集时小红书可以填充；`_ai_fills` 按平台隔离
- 任务状态下发 `failed_stage`（`collect` / `screen` / `fill`），异常标签的「重试」只重跑失败的那一段，不重跑已成功的采集
- 切前台按平台选窗口：`focus_chrome_window` 的窗口标题匹配原来写死 BOSS，小红书在跑也会去抢 BOSS 的窗口。改成按平台传 hints，找不到匹配窗口就不抢（宁可不切前台，也不点到错窗口上）
- `/api/ai/plan`、`/api/ai/screen`、`/api/ai/greeting`、`/api/ai/fill`、`/api/ai/fill/status`
- `ai.daily_limit`（默认 0 = 不限）：每日点「立即沟通」的可选上限；已联系过的岗位自动跳过
- `ai.max_inactive_days`（默认 3）：投前读招聘者活跃状态，超期直接跳过
- `ai.auto_after_collect`：采集结束后自动执行 `off` / `screen` / `fill`
- `ai.fill_gap_min` / `fill_gap_max` / `fill_settle`：填充节奏可调，默认 5~10s + 2s
- 修复填充后草稿丢失：改用 CDP `Input.insertText` 真实输入，并在导航前 blur 触发草稿保存
- `dispatch --force-refill`：跳过「已联系过」过滤，只用于补回丢失的草稿

- 采集前跳过公司不在线的岗位：读 `.boss-logo` 内的 `.boss-online-icon`，缺失即离线，不点击卡片、不读详情（`src/js/read_company_online.js` + `src/utils/company_online.py` + `BossAdapter.probe_online`）
- 采集速度档位 `slow` / `normal` / `fast`：调整点击前后等待、条间延时与间隔休息，不改变读取方式；前端「采集速度」下拉可选
- `click_vue.js` / `click_dom.js` 的点击等待改为 `__SCROLL_WAIT__` / `__CLICK_DELAY__` 占位符，由速度档位注入
- 复核队列定位后自动点击「立即沟通」打开聊天窗（`/api/focus` 新增 `open_chat`，默认开启；只点按钮、不发送消息）
- 假平台契约测试（`tests/test_fake_platform.py`）：零网络适配器跑通完整采集，并用 token 扫描拦住平台知识回流 `collector.py`
- 平台适配器自动发现：`create_adapter("<site>")` 按约定 import `src.adapters.<site>`，平台导入时自注册；新增平台不再需要改任何公共文件
- 运行资源按平台隔离：profile / 端口文件 / 输出目录 / tracking 都带 `platform` 维度；新增 `src/runtime.py` 持有每平台的 Tracker
- BOSS 迁移兼容：继续使用 `profiles/{browser}_profile` 与 `.cdp_port_{browser}`，首次读取时把旧 `output/tracking.json` 复制到 `output/boss/tracking.json`

### Changed

- AI 筛选提示词按渠道分叉：`load_prompts` / `prompt_fingerprint` 新增 `channel`（`chat` 默认、`email`），`chat` 的模板与指纹载荷字节不变，历史计划继续复用；`email`（小红书笔记）走独立的 `DEFAULT_USER_EMAIL` / `prompts/screen_user_email.md`，缺失字段填「未提供」，招呼语改为邮件正文开场段。`build_plan` 按采集文件所在平台选渠道并把 `channel` 写进计划，email 计划不会借到 chat 的缓存条目
- 公司在线探针改为按批预取：适配器新增可选的 `probe_online_batch(job_ids)`，每轮一次 evaluate 覆盖最多 40 张卡片，三态判定与证据不变；适配器未实现、批量异常或返回空时自动退回逐卡 `probe_online`（2026-12-07）
- 统计页主指标从「总投递数（只算 `submitted`）」改成「草稿填写数」，送达数退到副标题（ADR-0004）。原因：BOSS 全走 `prefill_chat`，一天填 25 份草稿，而顶部只显示智联那 1 条送达——数字不动、人却在干活，看着像统计坏了。标题刻意不叫「投递数」：那 25 份草稿一家公司都没收到
- 「成功率」改名「动作完成率」：原口径的分母本身就等于分子加上失败数，只要不报错就恒 100%，它测的是有没有报错，不是投得成不成。改成真实口径需要「草稿到底发出去没有」的数据，BOSS 现在拿不到
- 「AI 花费」改成「AI Token」：没配 `ai.pricing` 单价表时这一格只显示 token 数，框里写「花费」而显示 token 是名不副实。合计以万为单位保留一位小数，不足 1 万退回原始整数（不出「0.0 万」）
- `GET /api/stats` 的每个时间桶补上 `tokens_in` / `tokens_out`（空桶补 0），折线图才有东西可画；分桶 token 合计与 `totals` 一致
- 折线图纵轴从「AI 调用次数」换成每桶 token 合计（万），跟顶部 AI Token 口径对齐；一个 `ai_call` 事件都没有时仍退回画采集 + 筛选次数
- 柱状图左柱堆叠顺序改为「草稿贴基线、送达叠上面、跳过最上」，基线附近跟主数字是同一样东西；柱子颜色跟随所选平台（`--c-boss` / `--c-zhaopin`，全部平台时中性紫 `--c-all`），选哪个平台一眼可见。采集岗位数改用独立的青色 `--c-collected`——原来两者共用一色，选「全部平台」时两根柱一样紫分不出来
- 热力图改单色蓝阶五档（绿色在其它图里代表草稿，会串色），档位按当前区间最大值等分而不是写死阈值
- 统计页加明暗两套配色，默认明色，跟主界面共用 `localStorage["boss-theme"]`：右上角切换按钮写回同一个 key，`?theme=light|dark` 优先于本地偏好但不写回（看他人分享的链接不改掉自己的设置）。明色复用主界面中性骨架（`--app-bg:#eef0f3`、`--bg-panel:#ffffff`、`--accent:#18181b`），彩色只给图表

- 采集输出每条岗位新增 `platform` 字段（当前为 `boss`）；其余字段与旧输出一致
- 页面操作收敛到 `src/adapters/boss.py`：collector 与 dispatch 只调用适配器，不再直接写 BOSS 选择器
- 平台契约补齐：首页/登录 URL、刷新、列表与详情滚动都进适配器；`run_collection` 新增 `site` 参数，经 `src/adapters/registry.py` 解析适配器，引擎不再 import 具体平台类
- `BrowserManager` 的选页方法收敛为 `list_pages()`，平台归属与打分交给 `BossAdapter.owns_url` / `pick_target`
- 采集统计新增 `offline` / `online_unknown`：进度面板显示「离线跳过」「状态未知」，总结里「跳过」改为「(重复/薪资)」并单列离线与未知条数
- `/api/focus` 返回新增 `chat` 字段，报告沟通按钮是否点到；`Enter` 按钮文案改为「定位并沟通」
- `config.yaml` 的 `start_params` 新增 `speed`；旧配置按 `fast` / `safe_mode` 自动推导，不会强制改回慢速
- 采集输出目录改为 `output/{platform}/`（BOSS 为 `output/boss/`）；历史文件仍留在 `output/`，但新采集与复习队列只看新目录
- `config.yaml` 的 `start_params` 新增 `site`（默认 `boss`）
- `dispatch` 不再自己 new Tracker：由 runtime 注入，同一平台共享状态锁与每日配额
- 采集结束后 AI 钩子使用本次采集返回的确切文件，不再 glob 最新 `jobs_*.json`；`plan_path_for` 改为跟随源文件目录
- CDP 选页去平台化：`BrowserManager.list_pages` 返回全部 target，归属判断由适配器 `owns_url` 负责
- 启动后校验端口与页面归属，找不到本平台页面就关闭进程退出；二级平台不再扫描 9222-9229
- LLM 调用改为模块级全局限流：容量取 `ai.concurrency`，所有 `LLMClient` 共享，不再按实例各算一份
- 单槽状态按 `task_id` 索引：`Session` 与 `_ai_fill` 不再用全局单例；`/api/focus`、`/api/greet` 只拒绝同平台任务
- `/api/start` 与 `/api/ai/fill` 返回 `task_id`，`stop/pause/resume/ack/status` 与填充状态查询可带 `task_id`，缺省当前任务

---

## [0.2.0] - 2026-10-30

### Added

- 复核队列 `/review`：关键词/薪资/排除词筛选，↑↓ 切换，A 已投 / L 收藏 / S 跳过 / Enter 定位 / G 填招呼语
- 岗位列表新增「复核队列」入口（桌面端在系统浏览器打开）
- 复核页支持切换历史采集文件
- 最小单元测试：薪资解析、投递状态、查重口径
- agent 文档体系（`CLAUDE.md` / `AGENTS.md` / `LESSONS.md` / `docs/` / `prompts/`）

### Changed

- 查重口径从 `title + company` 扩展为 `title + company + 区域`，详情拿到 `encryptJobId` 后再精确查一次
- 复核历史文件时，`/api/focus` 与 `/api/greet` 会在所有采集文件中查找岗位
- 版本号统一为 `0.2.0`（`src/__version__.py` / `pyproject.toml` / `webui/package.json`）

### Fixed

- 薪资解析支持「8千-1.2万」这类两端单位不同的写法

---

## [1.0.0] - 2026-06-22

### Highlights

- Stable release of BOSS-Helper as a CDP-based browser assistant
- Desktop GUI (pywebview) and CLI modes
- Vue component tree extraction for job card data
- Detail panel reader via `$data.currentJob` / `$data.jobDetail`
- Configurable browse pacing for natural interaction rhythm
- JSON + Markdown output with deduplication

### Architecture

- Pure CDP communication via `Runtime.evaluate` (single command pattern)
- Login state detection: `bst` cookie → `ka=header-username` DOM fallback
- Interruptible sleep for responsive stop handling
- Full-chain debug tracer (NDJSON + human-readable logs)
- Auto port discovery for dev mode (backend + Vite)

---

## [0.1.0] - 2026-01-01

- Initial release (BOSS 直聘 V14)
