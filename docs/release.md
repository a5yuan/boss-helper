# 发布与打包

## 版本号

两处来源，发布前必须一起改（当前已统一为 `0.2.2`）：`src/_version.py` 是唯一真相，`src/__init__.py` 只做转出，不要再写字面量。

| 文件 | 用途 | 当前值 |
|---|---|---|
| `src/_version.py` | 运行时展示（启动日志、GUI），**唯一真相** | 0.2.2 |
| `pyproject.toml` | Python 包元数据 | 0.2.2 |
| `webui/package.json` | 前端包 | 0.2.2 |

**以 `src/_version.py` 为准**（用户实际看到的是它），其余两处跟随。

文件名叫 `_version.py` 而不是 `__version__.py`：后者会和包属性 `src.__version__`（字符串）同名，`import src.__version__ as v` 会拿到字符串而不是模块。

## 发布流程

`npm run release` → `scripts/release.js`：

1. 校验当前在 `main` 且工作区干净（会忽略 `release.js` / `package.json` 的改动）。
2. 读取 `origin/main-release` 或本地 `main-release` 作为基准。
3. 推送 `main` 到 `origin` 和 `gitee`。
4. 切到 `main-release`，`git reset --hard main`，再 `git reset --soft <上次发布基准>`。
5. 提交 `release: vX.Y.Z - <描述>`，打 tag `vX.Y.Z`。
6. 强推 `main-release` 和 tag 到两个远端，切回 `main`。

一键：

```bash
npm run release -- --version 0.2.1 --desc "修复复核队列定位"
```

**警告**：脚本对 `main-release` 执行 `reset --hard`。运行前确认该分支没有未备份的独立提交。失败时脚本会 `reset --hard HEAD` 并切回 `main`，不会自动恢复被覆盖的 `main-release` 提交。

## 打包 exe

```bash
python build_exe.py
```

步骤：`webui` 前端构建 → 清理 `dist/`、`build/` → 用 `.venv/Scripts/python.exe -m PyInstaller boss.spec --clean -y` → 拷 `使用说明.txt`。

产物：`dist/BOSS直聘助手/BOSS直聘助手.exe`。

注意：

- `boss.spec` 是手写文件，必须入库（`.gitignore` 里 `*.spec` 被忽略，但 `!boss.spec` 例外）。
- `server/static/` 是构建产物，不入库。
- PyInstaller 打包后 `sys.frozen` 为真：配置 / 输出 / profile / 城市缓存都在
  `%APPDATA%\boss-helper\`（`src/app_paths.py`），不再落 exe 目录——这是自动更新
  替换整个文件夹而不丢数据的前提。

## 自动更新产物

分发与更新机制见 ADR-0014。GitHub Release 需要**两个 assets**：

1. `BOSS直聘助手-vX.Y.Z.zip` —— onedir 目录整体压缩，解压后是
   `BOSS直聘助手/`（里面有 `.exe` 与 `_internal/`）。
2. `sha256.txt` —— 一行 `<hash>  <zip 文件名>`，和 `sha256sum` 输出一致。

`python build_exe.py` 之后执行：

```bash
python scripts/make_release.py
# → release/BOSS直聘助手-v0.2.2.zip
# → release/sha256.txt

gh release create v0.2.2 release/BOSS直聘助手-v0.2.2.zip release/sha256.txt \
  --notes-file <说明.md>
```

### sha256 从哪来（方案 a）

`src/update.py:check_latest` 在 assets 里找 `sha256.txt`（精确名优先，
其次 `*.sha256.txt` / `sha256*`），取出 64 位十六进制；没有时退回 GitHub
给 asset 算的 `digest` 字段。**两者都没有就不会给「立即更新」按钮**，
前端只提示新版本并给手动下载链接。

选方案 a 而不是「release body 里正则提取」：body 可以被随时编辑，格式
一改就解析不到；独立文件是发布流程的一部分，改不了它自己。GitHub 的
`digest` 字段不保证所有仓库都有，只当兜底。

### 为什么不能自己换文件

onedir 的 `.exe` 和 `_internal/` 正在被当前进程加载，Windows 不允许覆盖。
所以 `POST /api/update/apply` 只做三件事：下载 → 校验 SHA256 → 解压到
临时目录并生成一个 updater 批处理；然后起 updater 并 `os._exit(0)`。
批处理在**主进程退出后**才动手：

1. 按 PID 等主进程消失（拿不到 PID 时按镜像名 `BOSS直聘助手.exe`）。
2. `robocopy "%SRC%" "%DST%" /MIR` 把整个安装目录换成新包。
3. `start` 新 exe；robocopy 失败（退出码 ≥ 8）也把旧 exe 拉起来，
   不让用户双击没反应。
4. 删除临时解压目录并自删。

robocopy 输出写在 `%TEMP%\boss-helper-update.log`，换包出问题时先看它。

`/MIR` 会删掉新包里没有的文件，所以**用户数据必须在 `%APPDATA%`**
（`src/app_paths.py` 已经搬完）；安装目录要求当前用户可写，装在
`Program Files` 下会替换失败并提示。源码模式、非 Windows、采集 / 填充
任务运行中，接口都会直接拒绝。

### 仓库地址

默认查 `a5yuan/boss-helper`。fork 或内部测试可用环境变量覆盖：

```bash
set BOSS_UPDATE_REPO=<owner>/<repo>
```

## 发布前检查

- [ ] 三处版本号已同步
- [ ] `CHANGELOG.md` 已写本次变更
- [ ] `npm --prefix webui run build` 通过
- [ ] dev 模式手动跑一次采集 + `/review` 全流程
- [ ] `python build_exe.py` 产物能启动，`startup.log` 无异常
- [ ] `python scripts/make_release.py` 生成 zip + `sha256.txt`，zip 解压后是 exe + `_internal/`
- [ ] Release 的 assets 同时包含 zip 和 `sha256.txt`（缺哈希用户只能手动下载）
- [ ] `main-release` 没有会被 `reset --hard` 覆盖的独立提交
- [ ] 合规扫描通过（`.agents/workflows/compliance-check.md`）

## 返工率

`LESSONS.md` 底部表格记录返工数。连续多天返工率 > 15%，说明验证环节有系统性问题：先补验证步骤，不要继续加规则。
