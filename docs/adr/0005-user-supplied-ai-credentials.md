# AI 凭据由使用者自带，不内置共享密钥

AI 环节（筛选、招呼语）现在走本机 magpie 代理，地址和 key 写在 `config.yaml` 的 `ai` 段。这份文件在 `.gitignore` 里，所以仓库从来没带过密钥——但这也意味着**只有作者本人能跑 AI 环节**。别人 clone 下来，`ai.base_url` 是空的，采集能跑，筛选直接报 `PlanError`。

项目要给别人用，就不能共用一把 key：费用算谁的、额度被谁用完、简历内容发到哪个服务商，三件事都说不清。所以凭据必须由使用者自己提供，作者本人的 magpie 配置保持原样不动。

## Decision

**三层优先级**：环境变量 `BOSS_AI_API_KEY` / `BOSS_AI_BASE_URL` > DPAPI 加密的 `secrets.dat` > `config.yaml` 的 `ai` 段。后两层都允许只有 `base_url` 没有 key（本地 Ollama 这类不需要 key 的服务）。

**存储用 Windows DPAPI**，加密后写到 `%APPDATA%\boss-helper\secrets.dat`，不落项目目录——exe 可能装在不可写的位置，而 DPAPI 本来就绑当前机器+账户，放哪都不便携，不如统一。加密内容是一个 JSON：`{provider, base_url, api_key, model, ack_privacy}`。

**配置是一套**，一个 `base_url` + 一个 `model` 管所有环节。不做「筛选用便宜模型、招呼语用好模型」的双模型，也不做多套配置切换——真需要时再加，先别为假想需求付复杂度。

**没配 AI 不拦采集**。采集本身有价值，`jobs_*.json` 照常落盘；只是跳过筛选和填充，界面上挂一条「未配置 AI，本次只采集不筛选」，点一下跳设置。

**失败按可恢复性分开处理**：401/403 是配置错了，立刻中止 AI 环节、保留采集结果、弹窗直达设置页；429/5xx 是临时故障，退避重试 3 次，仍失败就降级为只采集。

**首次配置要勾一句隐私确认**：筛选会把简历摘要和岗位描述发送给使用者自己选的模型服务商。不勾不能保存。

## 被否掉的方案

- **内置作者的 magpie 地址当默认值**：别人点一下就花作者的钱，且 magpie 只在作者机器上可达，纯属误导。
- **只认环境变量**：exe 用户没有「设环境变量」这个概念，等于没配置入口。
- **明文写回 `config.yaml`**：和现状一样，但截图、发压缩包、共享屏幕都会漏 key。
- **启动时自动把明文 key 迁移进加密存储**：看着干净，但 `config.yaml` 一拷到别的机器就失效，反而制造「昨天还好好的」这类问题。
- **多套配置 + 下拉切换**：现在只有一个真实用户场景，多出来的状态机没人验证。

## Consequences

`load_ai_config()` 的返回值多一个「来源」字段（`env` / `secrets` / `file`），设置页要显示它——用户看到「来自 config.yaml（明文）」才知道该不该点迁移按钮。

`secrets.dat` 拷到别的机器解不开，DPAPI 的 `CryptUnprotectData` 会失败。这种情况必须当成「没配」处理并提示重新填写，不能抛原始错误码。

调用失败分成 `AuthError` 和 `RateLimitError` 两类之后，`session.ai_after_collect` 和 `pipeline` 两处都要认这两种，否则降级路径只有一条腿。

这套东西只解决「谁的 key」，不解决「打包成 exe」。exe 分发的复杂度主要在 pywebview 和浏览器 CDP，不在这里。
