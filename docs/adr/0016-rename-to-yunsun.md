# 改名：BOSS-Helper → 云隼 / yunsun

## 背景

2026-12-10 定完图标后，用户提出名字也要调整。三个理由，按硬度排序：

1. **事实错误**：ADR-0013 之后已支持小红书、智联多平台，叫「直聘助手」在描述一个已经不成立的范围。
2. **商标**：`BOSS` 是看准科技的商标。v0.2.3 已经把 exe 公开发到 GitHub Release，把别人的商标
   印在可执行文件和窗口标题上，不合适。
3. **可搜性**：`boss-helper` 搜出来全是 BOSS 直聘官方的东西。

## 决策

### 1. 中文名「云隼」，英文 `yunsun`

- 隼是猛禽，云 + 隼 = 高处俯看，与图标（鹰头）同一套意象
- `yunsun` 六个字母、无同名、无生僻字，可直接做 repo / 包名 / 目录名
- 「云隼」本身不带「求职」，功能信号由窗口标题与 README 副标题承担

### 2. 否决「云中君」

用户提的第一个方案，概念上其实更准 —— 屈原《九歌》「灵皇皇兮既降，猋远举兮云中」，
降下来看一眼就飞回云里，正是「只读、不请求」的古代版本。

否决理由是落地层面：
- **它同时是《王者荣耀》的英雄名**。中文语境下这三个字的第一联想是那个角色，品牌搜索会被淹没
- 游戏角色名通常带注册商标（未逐个核验，但风险方向明确）—— 等于从 BOSS 的坑换到另一个坑
- `yunzhongjun` 11 个字母，做 repo / 包名 / `%APPDATA%` 目录都不好用

## 改动清单

| 位置 | 现值 | 改为 | 备注 |
|---|---|---|---|
| `boss.spec` | `APP_NAME` / `APP_EXE_NAME` = `BOSS直聘助手` | `云隼` | 产物 `云隼/云隼.exe` |
| `src/app_paths.py` | `APP_DIR_NAME = "boss-helper"` | `yunsun` | **触发数据搬迁**，见下 |
| `src/single_instance.py` | mutex `Local\BOSS-Helper-SingleInstance`，窗口标题 hints | `Local\YunSun-SingleInstance` + 新标题 | 旧 hints 保留一版，避免升级瞬间双开 |
| `src/tray.py` | 托盘名 `boss-helper` | `yunsun` | |
| `src/update.py` | `DEFAULT_REPO`、`User-Agent`、temp 前缀 | `a5yuan/yunsun` | repo 改名后同步 |
| `pyproject.toml` | `name` / URLs | `yunsun` | 包名也改 |
| `scripts/make_release.py` | zip 名 | `YunSun-vX.Y.Z.zip` | **asset 名走 ASCII**：v0.2.3 的中文名被 GitHub 吞成 `BOSS.-v0.2.3.zip` |
| `tests/*` | 断言里的名字 | 同步 | `test_update` / `test_paths` / `test_secrets_store` |
| `README*` / `docs/release.md` / `release/notes.md` | 品牌名 | 同步 | 历史 Release 里的旧名不动 |

## 数据搬迁（`%APPDATA%\boss-helper` → `%APPDATA%\yunsun`）

首次启动时执行，条件与顺序：

1. 新目录不存在 **且** 旧目录存在 → `shutil.copytree` 到新目录
2. 校验关键文件（`config.yaml`、`secrets`、`output/` 条数）与旧目录一致
3. 校验通过后写标记文件 `migrated-from-boss-helper.txt`，**旧目录保留不动**

失败处理：任何一步异常 → 回滚（删新目录）、写日志、**继续用旧目录跑**，不阻塞启动。
宁可名字不对，也不能让用户开不了程序。

**旧目录永不删除。** 用户真实的 config / output / 已发邮件记录都在里面。

## 验收

- [ ] 装新版本后，配置 / 简历 / 历史记录全在，无需重配
- [ ] 旧目录仍在，且内容未被改动
- [ ] 搬迁日志有明确一条记录（成功或回退）
- [ ] 托盘、窗口标题、exe 名、任务管理器进程名都是云隼 / yunsun
- [ ] 自动更新：老版本（0.2.3，指向旧 repo）仍能查到新版本（GitHub 301 需实测）
- [ ] 全新机器（无旧目录）首次启动不报错

## 风险

- **repo 改名后老版本自动更新**：老代码里的 `DEFAULT_REPO` 是 `a5yuan/boss-helper`，依赖 GitHub 301。
  `urllib` 跟不跟重定向要实测；跟丢 → 老用户收不到更新，只能手动下载。这是最大的一处不确定。
- **改名与图标同一批提交**，回滚粒度变粗。建议分成两个 commit：先改名，再换图标。

## 实施细节（2026-12-10 落地）

实施时发现四处需要偏离上面的清单，都记在这里：

1. **localStorage 的键刻意不改**：`boss-helper:onboarding-completed` / `boss-helper:risk-acknowledged` /
   `boss-helper:open-platforms` / `boss-helper:last-platform`。改了等于让所有用户重新走一遍引导和风险确认，
   而旧名在界面上不可见。这四处是**唯一保留旧名的地方**，除了迁移逻辑本身。
2. **搬迁由入口显式打开**：`app_paths.APP_DIR_MIGRATION_ENABLED`，默认 False，
   `run_gui.py` 与 `main.py` 在导入任何 config 之前置 True。
   否则跑一遍测试就会去动用户真实的 `%APPDATA%` —— 测试永远不写真实数据目录。
3. **环境变量名保留**：`BOSS_APPDATA_DIR` / `BOSS_DATA_DIR` / `BOSS_UPDATE_REPO` 不改，
   它们是脚本与测试的接口，改名会静默破坏现有用法。等真需要时再一起换。
4. **图标文件已随改名重命名** `boss_helper.ico` → `yunsun.ico`（内容仍是旧占位图，换图单独一个提交）。

新增测试 5 条（`tests/test_paths.py:TestLegacyAppDirMigration`）：拷贝并保留旧目录、新目录已存在不覆盖、
无旧目录返回空、搬迁失败回退旧目录、开关关闭时不动真实目录。

