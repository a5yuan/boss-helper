# 子系统：一键自动更新

## 职责

- `src/update.py`：查 GitHub Releases、下载、SHA256 校验、生成 updater 批处理。
- `server/app.py` 的 `/api/update/*`：把纯逻辑接到 HTTP，管理一次更新的全局状态，
  起 updater 后退出主进程。
- `webui/src/components/UpdateNotice.vue`：启动时检查、显示提示条、下载进度、
  错误回显。

不负责：打包（`build_exe.py`）、发布（`scripts/make_release.py` / `docs/release.md`）、
启动时自动检查（留给 `run_gui.py` 后续接入）。

## 不变量

- **没校验哈希不下载、不换包**。`sha256` 为空时 `download` 直接拒绝，前端也不给
  「立即更新」。
- **版本号只有一个来源**：`src/_version.py`；检测用数字段比较，`v0.2` 与 `0.2.0`
  视为相同。
- **检查失败不抛异常、不弹全局错误**：返回 `{ok: false, error}`，界面安静地不提示。
- **`apply_update` 不碰安装目录**：当前进程还占着 exe，只解压到临时目录并生成脚本；
  替换由 updater 在主进程退出后做。
- **一次只允许一个更新任务**；采集 / 批量填充运行中拒绝更新。
- **源码模式、非 Windows 拒绝自动更新**（没有可替换的 exe）。

## 依赖方向

```
server.app → src.update → 标准库 + requests（延迟导入）
webui → /api/update/*（HTTP）
src.update -×-> server.*（唯一例外：函数内延迟 import tracer）
```

## 关键文件

| 文件 | 作用 |
|---|---|
| `src/update.py` | `check_latest` / `verify_sha256` / `download` / `apply_update`、updater 批处理模板 |
| `server/app.py` | `/api/update/check`、`/api/update/apply`、`/api/update/status`、`_run_update` |
| `webui/src/components/UpdateNotice.vue` | 提示条、进度轮询、错误显示 |
| `webui/src/api.ts` | `UpdateInfo` / `UpdateStatus` 与三个方法 |
| `scripts/make_release.py` | 打包后生成 zip + `sha256.txt` |
| `docs/release.md` | 发布产物、哈希方案、换包逻辑 |

## 已知陷阱

- **onedir 不能原地覆盖**：exe 与 `_internal/` 被加载中，Windows 会拒绝写。必须
  先退出再换，所以 updater 按 PID 等主进程消失。
- **`/api/update/apply` 用 `os._exit(0)`**：uvicorn 的关闭钩子不会跑，已落盘的数据
  不受影响；不要在退出前做需要 flush 的新逻辑。
- **robocopy `/MIR` 会删掉安装目录里新包没有的文件**：用户数据必须在 `%APPDATA%`
  （`src/app_paths.py`），否则一次更新就冲掉。
- **发布漏传 `sha256.txt`**：`check_latest` 会回退到 asset 的 `digest` 字段；两者都
  没有时更新仍被检测到，但只能手动下载。
- **updater 批处理是 UTF-8 + `chcp 65001`**：中文安装路径不能按系统 ANSI 写，否则
  路径乱码后 robocopy 找不到目录。
- **临时解压目录要留给 updater**：`apply_update` 成功时不删（脚本还要当 SRC），
  失败时才清；脚本最后自己 `rmdir` 并自删。
- **下载走 `dest.part`**：校验通过才 `os.replace`，失败清半截文件；不能先写正名。

## 测试方式

```bash
.venv/Scripts/python -m unittest tests.test_update tests.test_update_api -v
```

全部假 HTTP，不打真网。界面验证（真 WebView2）：

```bash
WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS=--remote-debugging-port=9334 \
  .venv/Scripts/python.exe run_gui.py --port 8849 --backend-port 8849
python scripts/desktop_shot.py eval "document.body.innerText" --port 9334
```
