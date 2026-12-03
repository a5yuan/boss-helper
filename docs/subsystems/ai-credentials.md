# 子系统：AI 凭据

改动 AI 配置的读取、存储、校验、界面入口之前读本文件。决策背景见 [ADR-0005](../adr/0005-user-supplied-ai-credentials.md)。

## 职责

决定「这次调模型用哪把 key、连哪个地址、用哪个模型」，并把结果交给 `src/ai/`。

**不负责**：不发请求、不管重试、不管筛选逻辑。`client.py` 拿到的已经是解析好的配置。

## 不变量

- **密钥永远不进仓库**。`secrets.dat` 在 `%APPDATA%`，`config.yaml` 在 `.gitignore`，环境变量在用户系统里。三者都不出现在 git 历史中。
- **解析链只有一条**：环境变量 > `secrets.dat` > `config.yaml`。任何新代码读 AI 配置都必须走 `load_ai_config()`，不许自己 `os.environ.get` 或直接读 yaml。
- **`load_ai_config()` 永远返回「来源」字段**（`env` / `secrets` / `file` / `none`）。界面靠它决定显示什么，日志靠它排查「为什么我的 key 没生效」。
- **解不开的 `secrets.dat` 等于没配**，不是错误。DPAPI 在换机器、换账户后必然解不开，这时要静默降级到下一层并提示重填，不能把 `CryptUnprotectData` 的 HRESULT 抛给用户。
- **`ack_privacy` 没勾过就不许保存**。隐私确认是保存的前置条件，不是展示用的装饰。

## 依赖方向

```
src/ai/*            ← 允许依赖 src/config.load_ai_config()
server/app.py       ← 允许依赖 secrets_store（读写、测试连接）
webui SettingsDialog ← 只经 server API，不直接碰文件

secrets_store → 只依赖标准库（ctypes 调 CryptProtectData / CryptUnprotectData）
secrets_store ✗→ 不依赖 src/ai、server、requests
```

`secrets_store` 不许 import `requests`：测试连接是 `server` 的事，存储层只管存取。

## 关键文件

| 文件 | 作用 |
|---|---|
| `src/utils/secrets_store.py` | DPAPI 加解密、`secrets.dat` 读写、三层解析 |
| `src/config.py`（`load_ai_config`） | 唯一的配置读取入口，返回含来源的 dict |
| `src/ai/client.py` | 把 HTTP 401/403 映射成 `AuthError`、429/5xx 映射成 `RateLimitError` |
| `server/app.py` | `GET/PUT /api/ai/config`、`POST /api/ai/test`、`GET /api/ai/models` |
| `webui/src/components/SettingsDialog.vue` | 齿轮弹窗，AI 模型分组 |
| `config.example.yaml` | 模板里的 `ai` 段注释说明三层优先级 |

## 接口约定

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/api/ai/config` | 返回 `{provider, base_url, model, has_key, source, ack_privacy}`。**永远不返回 key 本身**，只返回是否已配置 |
| PUT | `/api/ai/config` | 保存；`api_key` 为空表示「不修改」而非「清空」，清空要走显式 `clear_key: true` |

> `clear_key` 目前只有 CLI 在用，界面故意不给入口（ADR-0006 只有六个字段）。**它不是死代码，别删**：以后要多套配置或团队部署时需要程序化清空。
| POST | `/api/ai/test` | 发一条 1 token 的 chat 请求，返回 `{ok, latency_ms, error_type}` |
| GET | `/api/ai/models` | 拉 `/models` 列表，失败返回空数组而不是 500 |

`GET` 不返回 key 是硬要求：设置页会把响应打进浏览器控制台，泄露路径太多。

## 错误分类

| HTTP | 异常 | 处置 |
|---|---|---|
| 401 / 403 | `AuthError` | 立即中止 AI 环节，保留采集结果，弹窗直达设置页 |
| 429 | `RateLimitError` | 指数退避重试 3 次，仍失败则降级为只采集 |
| 5xx / 连接失败 | `RateLimitError`（同临时故障） | 同上 |
| 400 | `LLMError` | 大概率是模型名写错，报错里带上模型名和 base_url |

## 设置界面

字段和取舍见 [ADR-0006](../adr/0006-minimal-ai-settings-form.md)。布局照参考图的行式结构（左 label 右控件），但嵌在设置弹窗里，不单独再开一层模态。

```
┌ 设置 ────────────────────────────────┐
│ AI 模型                              │
│                                      │
│ 服务商   [ DeepSeek            ▾ ]   │
│ Base URL [ https://...          ]    │
│ API 密钥 [ ••••••••••••        ] 显示 │
│          来自 config.yaml（明文） 迁移 │
│ 模型     [ deepseek-chat       ▾ ] 获取│
│ 测试连接  已连通 · 420ms · 12 个模型  │
│ ☑ 筛选时会把简历摘要和岗位描述发送给  │
│   你配置的模型服务商                  │
│                         [ 取消 ] [保存]│
└──────────────────────────────────────┘
```

### 状态

| 状态 | 表现 |
|---|---|
| 未配置 | Base URL 空；「获取模型」「测试连接」置灰（没有地址可测） |
| 来源为 `file` | 密钥框下方显示「来自 config.yaml（明文）」+「迁移到加密存储」 |
| 来源为 `env` | 密钥框只读，显示「来自环境变量，界面不可修改」 |
| 测试中 | 按钮转圈并禁用，防止连点 |
| 测试 401 | 显示「密钥无效」，不弹全局错误 |
| `/models` 拉不到 | 模型行降级为纯输入框，提示「该服务商不提供模型列表，请手填」 |

### 交互约定

- 选预设服务商 → 自动填 `base_url`，**不动**已填的 key 和 model。
- 密钥框永远不回显真实值。`GET /api/ai/config` 只给 `has_key`，界面显示为占位点。
- 保存时密钥框为空 = 不修改。**界面不提供清空**：清空是不可逆且低频的操作，做成按钮只增加误触风险；真要清空走 `python -m src.ai config clear`（ADR-0006 的六字段里也没有这个动作）。
- 保存成功后就地刷新来源徽标，不关闭弹窗——用户能立刻确认「现在是加密存储了」。

## 已知陷阱

- `config.yaml` 里的 `ai.api_key` 是明文。**不要**在启动时自动迁移并删除它——用户把 `config.yaml` 拷到另一台机器就失效了，制造「昨天还能用」的困惑（ADR-0005）。
- `%APPDATA%` 在部分精简系统上没定义，取不到时要回退到 `~/.config/boss-helper/`，否则首次保存直接抛 `KeyError`。
- `PUT` 时 `api_key` 传空字符串是「保持不变」，不是「清空」。前端表单回显时 key 位置是空的，很容易误判成「用户删了 key」。
- 预设服务商的 `base_url` 末尾不要带 `/chat/completions`，`client.py` 会自己拼。带了会得到 404，报错看起来像 key 错了。

## 测试方式

纯逻辑部分（优先级解析、`secrets.dat` 加解密往返、401/429 映射）都可以单测，DPAPI 在 CI 上不可用，用 monkeypatch 替换 `CryptProtectData` 的实现即可。

手动验证：

1. 清空三层配置，启动 → 顶部出现「未配置 AI」，点采集能正常跑完，只是没有筛选结果。
2. 设置页填 DeepSeek 地址和 key，点测试连接 → 显示延迟和模型列表；保存后重新采集 → 筛选正常。
3. 故意填错 key → 采集跑完、筛选立刻中止、弹窗指向设置页，`jobs_*.json` 仍然存在。
4. 把 `secrets.dat` 用另一个 Windows 账户打开 → 按「未配置」处理，不崩。
