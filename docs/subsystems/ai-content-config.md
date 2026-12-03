# 子系统：AI 内容配置（简历与提示词）

改动简历路由、提示词加载、计划缓存键之前读本文件。凭据部分见 [`ai-credentials.md`](./ai-credentials.md)，决策背景见 [ADR-0007](../adr/0007-configurable-resume-and-prompts.md)。

## 职责

决定「这次筛选用哪份简历、按什么提示词」。把这些从代码和 yaml 里搬到界面可管。

**不负责**：凭据（`ai-credentials.md`）、执行参数（仍在 `config.yaml`）、筛选逻辑本身。

## 不变量

- **默认提示词必须在代码里有一份。** `prompts/` 被删、被改坏、被 gitignore 忽略后程序仍要能跑。文件只做覆盖，不做唯一来源。
- **提示词指纹进计划缓存键。** 缓存键 = 采集文件名 + 简历指纹 + 提示词指纹 + 模型名。任一变化必须重建计划，否则「改了提示词没反应」是最难排查的一类问题。
- **简历是路径引用，不复制。** 界面上传只写路径；文件内容变化靠指纹自动感知。
- **路径失效要报，不能静默按空简历筛。** 文件不存在时 `load_resume` 必须抛错并在界面提示「简历文件找不到了，请重新选择」。
- **用户模板的占位符不许丢。** 保存前校验 `.format()` 需要的全部键，缺一个就拒绝保存。

## 依赖方向

```
src/ai/prompts.py（新增）  ← 允许依赖 src/config、标准库
src/ai/screen.py           → 依赖 prompts.load_prompts()
server/app.py              → 依赖 prompts（读写）、resume 库（列表）
webui SettingsDialog       → 只经 server API
```

`prompts.py` 不许依赖 `screen.py`（会形成环）。默认值常量放在 `prompts.py` 里，`screen.py` 只调用。

## 关键文件

| 文件 | 作用 |
|---|---|
| `src/ai/prompts.py` | 默认常量、`load_prompts()`（文件覆盖 + 校验）、`prompt_fingerprint()`、`save_prompts()`、`reset_prompts()` |
| `prompts/screen_system.md` | 用户覆盖的系统提示词（gitignore） |
| `prompts/screen_user.md` | 用户覆盖的用户模板（gitignore） |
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
- **模型名换了的计划不该沿用**：同一批岗位用 gpt-4 筛过、换成便宜模型后仍显示旧结论，会让人误以为换了模型没差别。

## 测试方式

`prompts.py` 是纯逻辑，全部可单测：默认值加载、文件覆盖、缺占位符拒绝、指纹随内容变化、reset 回默认。

手动验证：

1. 改用户模板里的一句话 → 保存 → 重跑筛选，日志里能看到计划被重建（不是复用）。
2. 把 `prompts/screen_user.md` 删掉 → 界面显示默认文本，筛选照常跑。
3. 界面里把 `{resume}` 删掉 → 保存被拒，提示缺 `resume`。
4. 简历列表里放一个不存在的路径 → 列表标红，筛选中止并提示重新选择。
