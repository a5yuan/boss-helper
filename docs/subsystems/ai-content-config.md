# 子系统：AI 内容配置（简历与提示词）

改动简历路由、提示词加载、计划缓存键之前读本文件。凭据部分见 [`ai-credentials.md`](./ai-credentials.md)，决策背景见 [ADR-0007](../adr/0007-configurable-resume-and-prompts.md)。

## 职责

决定「这次筛选用哪份简历、按什么提示词」。把这些从代码和 yaml 里搬到界面可管。

**不负责**：凭据（`ai-credentials.md`）、执行参数（仍在 `config.yaml`）、筛选逻辑本身。

## 不变量

- **默认提示词必须在代码里有一份。** `prompts/` 被删、被改坏、被 gitignore 忽略后程序仍要能跑。文件只做覆盖，不做唯一来源。
- **提示词指纹进计划缓存键。** 缓存键 = 采集文件名 + 简历指纹 + 提示词指纹 + 模型名。任一变化必须重建计划，否则「改了提示词没反应」是最难排查的一类问题。
- **指纹按渠道隔离。** `chat` 的载荷仍是 `system + "\x00" + user`（历史计划的 `prompt_hash` 就是它，不能变）；`email` 额外前缀 `channel + "\x00"`。两个渠道的指纹永不相等，email 计划不会复用 chat 的缓存条目。
- **简历是路径引用，不复制。** 界面上传只写路径；文件内容变化靠指纹自动感知。
- **路径失效要报，不能静默按空简历筛。** 文件不存在时 `load_resume` 必须抛错并在界面提示「简历文件找不到了，请重新选择」。
- **用户模板的占位符不许丢。** 保存前校验 `.format()` 需要的全部键，缺一个就拒绝保存。

## 依赖方向

```
src/ai/prompts.py（新增）  ← 允许依赖 src/config、标准库
src/ai/screen.py           → 依赖 prompts.load_prompts(channel)、prompts 的渠道常量
server/app.py              → 依赖 prompts（读写）、resume 库（列表）
webui SettingsDialog       → 只经 server API
```

`prompts.py` 不许依赖 `screen.py`（会形成环）。默认值常量放在 `prompts.py` 里，`screen.py` 只调用。

## 渠道（channel）

`CHANNELS = ("chat", "email")`，`chat` 是默认值。渠道只决定 **user 模板**，
system 提示词两边共用。

| 渠道 | 用途 | 覆盖文件 | 默认模板 |
|---|---|---|---|
| `chat` | BOSS / 智联，聊天投递 | `prompts/screen_user.md` | `DEFAULT_USER` |
| `email` | 小红书笔记，邮件投递（ADR-0009） | `prompts/screen_user_email.md` | `DEFAULT_USER_EMAIL` |

渠道 → 文件 / 模板是两张注册表（`USER_FILES` / `USER_TEMPLATES`），新增渠道只加一行。
`load_prompts()` 不传参等于 `load_prompts("chat")`，行为与渠道化之前完全一致；
未知渠道抛 `ValueError`。

`screen.channel_for_job(job)` 看 `job["platform"] == "xhs"`（兼容 `source == "xhs-note"`），
`channel_for_platform(platform)` 看平台名；其余与未知值都回落 `chat`。
`build_plan` 优先用采集文件所在平台决定渠道；文件被挪出 `output/{platform}/`
导致路径推不出平台时，回落到第一条岗位的 `platform`。渠道写进计划的 `channel`
字段，并传给 `screen_jobs` / `analyze_job`。

`email` 的 `_brief` 把笔记里没有的字段填成「未提供」：`company`、`experience`、
`degree` 为空时，以及 `salary` 为空或等于采集占位符「面议」时。模板里不出现
`stage` / `scale` / `industry`（小红书没有这些字段，避免空括号）。

> 设置弹窗的提示词接口目前只读写 `chat` 的覆盖文件；`screen_user_email.md`
> 由用户直接放在 `prompts/` 下生效，接口不展示也不校验它。

## 关键文件

| 文件 | 作用 |
|---|---|
| `src/ai/prompts.py` | 默认常量、渠道注册表、`load_prompts(channel)`（文件覆盖 + 校验）、`prompt_fingerprint(channel)`、`save_prompts()`、`reset_prompts()` |
| `prompts/screen_system.md` | 用户覆盖的系统提示词（gitignore） |
| `prompts/screen_user.md` | 用户覆盖的 chat 用户模板（gitignore） |
| `prompts/screen_user_email.md` | 用户覆盖的 email 用户模板（gitignore） |
| `src/ai/screen.py` | 原来硬编码的两个常量移出，改为 `load_prompts()` |
| `src/ai/pipeline.py` | 缓存键加提示词指纹与模型名 |
| `src/ai/resume.py` / `ResumeLibrary` | 简历列表读取与指纹 |
| `server/app.py` | `/api/ai/resumes`、`/api/ai/pick-resume`、`/api/ai/prompts` 等 |

> 设置弹窗现在有三组：AI 模型（六行，见 ADR-0006）、简历、提示词。三组各自保存、互不影响；底部只有「关闭」，不要做成一个「全都存」的按钮。

## 接口约定

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/api/ai/resumes` | 返回 `[{path, label, keywords, is_default, exists}]`；`exists` 由服务端现查，路径失效要能看到 |
| PUT | `/api/ai/resumes` | 整表覆盖；每一项校验路径存在（失效的允许保留但标记） |
| POST | `/api/ai/pick-resume` | 弹系统文件对话框，返回绝对路径；用户取消返回 `{cancelled: true}`，不报错 |
| GET | `/api/ai/prompts` | 返回 `{system, user, is_custom_system, is_custom_user, placeholders}` |
| PUT | `/api/ai/prompts` | 校验占位符后写 `prompts/*.md`；缺键返回 400 并指出缺哪个 |
| POST | `/api/ai/prompts/reset` | 删文件回到默认；body 里指定 `part: "system" \| "user" \| "all"` |

`GET /api/ai/prompts` 永远返回**当前生效的文本**（默认或覆盖），界面直接把它填进编辑框。

## 已知陷阱

- **tkinter 文件对话框在接口线程里会崩**：FastAPI 同步接口跑在线程池，tkinter 要求主线程。改成起子进程跑 PowerShell 的 `System.Windows.Forms.OpenFileDialog`，拿 stdout 里的路径。
- **`str.format` 和 JSON 花括号冲突**：用户模板里本来就有 `{{"score": 0}}` 这种转义写法，校验占位符时要用 `string.Formatter().parse()` 找真实字段名，不能用正则数 `{`。
- **提示词指纹不要只哈希 system**：用户常改的是 user 模板里的判定规则，漏掉它等于缓存永远不失效。
- **chat 的指纹载荷不能动**：`system + "\x00" + user` 是历史 `prompt_hash` 的原值，加前缀或改分隔符会让所有旧计划无谓失效。渠道隔离靠 email 前缀，不靠改 chat。
- **模型名换了的计划不该沿用**：同一批岗位用 gpt-4 筛过、换成便宜模型后仍显示旧结论，会让人误以为换了模型没差别。

## 测试方式

`prompts.py` 是纯逻辑，全部可单测：默认值加载、文件覆盖、缺占位符拒绝、指纹随内容变化、reset 回默认。
`tests/test_prompt_channels.py` 额外锁两件事：chat 渲染出的 user prompt 与渠道化之前的模板逐字节相同；
email 模板含「未提供」占位说明、不含「BOSS 直聘」，且两个渠道的指纹不相等。

手动验证：

1. 改用户模板里的一句话 → 保存 → 重跑筛选，日志里能看到计划被重建（不是复用）。
2. 把 `prompts/screen_user.md` 删掉 → 界面显示默认文本，筛选照常跑。
3. 界面里把 `{resume}` 删掉 → 保存被拒，提示缺 `resume`。
4. 简历列表里放一个不存在的路径 → 列表标红，筛选中止并提示重新选择。
