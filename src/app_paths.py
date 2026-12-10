"""用户数据路径的唯一入口。

打包（``sys.frozen``）后程序会被「下载新包 → 替换整个文件夹」地自动更新，
所以**凡是用户产生的数据都不能留在 exe 目录**，否则一次更新就被冲掉。
本模块把「数据放哪」集中成一处，其他模块不再各自拼 ``%APPDATA%``：

- :func:`app_data_dir` —— 所有用户数据（密钥 / 简历 / 附件）的根，恒为用户级目录。
- :func:`data_root` —— 配置 / 输出 / 浏览器 profile / 城市缓存的根：源码模式
  仍是项目目录（不改变开发习惯），打包模式是 :func:`app_data_dir`。
- :func:`migrate_legacy_data` —— 打包模式首次启动时，把旧 exe 目录里的
  ``config.yaml`` 与 ``output/`` 复制过来。浏览器 profile 动辄 GB，只提示
  重新登录，不阻塞启动去拷。

只依赖标准库，供 config / secrets / 简历 / 附件等最底层模块 import。
"""
from __future__ import annotations

import os
import shutil
import sys

APP_DIR_NAME = "yunsun"

# 改名前的目录名（BOSS-Helper 时期）。首次启动会把它们拷进 APP_DIR_NAME。
LEGACY_APP_DIR_NAMES = ("boss-helper",)
# 搬迁成功的标记文件，同时记录来源路径，便于排查。
LEGACY_MARKER = "migrated-from-boss-helper.txt"

# 只有真正的入口（run_gui / main）会把它打开。测试 import 本模块时保持关闭，
# 否则跑一遍测试就会去动用户真实的 %APPDATA%。
APP_DIR_MIGRATION_ENABLED = False

# 搬迁失败时指向旧目录，让程序继续用旧数据跑 —— 名字可以不对，程序必须能开。
_legacy_fallback: str | None = None


def is_frozen() -> bool:
    """是否运行在 PyInstaller 打出来的 exe 里。"""
    return bool(getattr(sys, "frozen", False))


def project_dir() -> str:
    """项目根目录（``src/`` 的上一级）。打包后是解包目录，**不可写、会随更新消失**。"""
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def exe_dir() -> str:
    """可执行文件所在目录；源码模式下退化为项目根目录。"""
    if is_frozen():
        return os.path.dirname(os.path.abspath(sys.executable))
    return project_dir()


def app_data_dir() -> str:
    """用户级数据目录：``%APPDATA%\\yunsun``。

    ``APPDATA`` 在精简系统上可能没定义，那时回退 ``~/.config/yunsun``。
    源码模式也用它 —— 密钥、简历这类数据本来就不该落进仓库。

    环境变量 ``BOSS_APPDATA_DIR`` 可整体覆盖（测试/截图用独立目录，不碰真实凭据）。

    若 :func:`migrate_legacy_app_dir` 搬迁失败，这里会退回旧目录，
    宁可目录名不对，也不能让用户开程序就丢配置。
    """
    override = (os.environ.get("BOSS_APPDATA_DIR") or "").strip()
    if override:
        return override
    appdata = (os.environ.get("APPDATA") or "").strip()
    if appdata:
        target = os.path.join(appdata, APP_DIR_NAME)
    else:
        target = os.path.join(os.path.expanduser("~"), ".config", APP_DIR_NAME)
    if _legacy_fallback and not os.path.isdir(target):
        return _legacy_fallback
    return target


def data_root() -> str:
    """配置 / 输出 / profile / 城市缓存的根目录。

    打包模式搬出 exe 目录（自动更新的前提）；源码模式保持项目目录不变。

    环境变量 ``BOSS_DATA_DIR`` 可整体覆盖 —— 测试/截图指向独立目录，
    保证不会读写到用户真实的 ``config.yaml`` / ``output/`` / 登录态。
    """
    override = (os.environ.get("BOSS_DATA_DIR") or "").strip()
    if override:
        return override
    if is_frozen():
        return app_data_dir()
    return project_dir()


def config_path() -> str:
    """``config.yaml`` 的完整路径。"""
    return os.path.join(data_root(), "config.yaml")


def default_output_dir() -> str:
    """未配置输出目录时的默认值（``<root>/output``）。"""
    return os.path.join(data_root(), "output")


def profiles_root() -> str:
    """浏览器 profile 的根目录（``<root>/profiles``）。"""
    return os.path.join(data_root(), "profiles")


def city_cache_path() -> str:
    """城市编码缓存（``<root>/data/city_map.json``）。"""
    return os.path.join(data_root(), "data", "city_map.json")


def runtime_file(name: str) -> str:
    """运行期小文件（如 ``.cdp_port_*``）的路径。打包后不再写进 exe 目录。"""
    return os.path.join(data_root(), name)


def migrate_legacy_data() -> list[str]:
    """把旧版留在 exe 目录里的用户数据搬进 :func:`app_data_dir`。

    只在打包模式且有差异时动手；源码模式直接返回空列表。动作以
    「可读的一句话」返回，由调用方（config）写 tracer —— 这里不 import
    server，保持本模块是纯标准库叶子。

    幂等：目标已存在就跳过，所以中途失败下次启动会重试，不会覆盖新数据。
    profile 目录可达数 GB，**不自动复制**，只返回提示让用户重新登录。
    """
    if not is_frozen():
        return []

    target = app_data_dir()
    source = exe_dir()
    if os.path.abspath(target) == os.path.abspath(source):
        return []

    actions: list[str] = []

    src_config = os.path.join(source, "config.yaml")
    dst_config = os.path.join(target, "config.yaml")
    if os.path.isfile(src_config) and not os.path.exists(dst_config):
        try:
            os.makedirs(target, exist_ok=True)
            shutil.copy2(src_config, dst_config)
            actions.append(f"已迁移旧配置 {src_config} → {dst_config}")
        except OSError as exc:
            actions.append(f"迁移旧配置失败（{src_config} → {dst_config}）：{exc}")

    src_output = os.path.join(source, "output")
    dst_output = os.path.join(target, "output")
    if os.path.isdir(src_output) and not os.path.exists(dst_output):
        try:
            shutil.copytree(src_output, dst_output)
            actions.append(f"已迁移旧输出目录 {src_output} → {dst_output}")
        except OSError as exc:
            actions.append(f"迁移旧输出目录失败（{src_output} → {dst_output}）：{exc}")

    src_profiles = os.path.join(source, "profiles")
    dst_profiles = os.path.join(target, "profiles")
    if os.path.isdir(src_profiles) and not os.path.exists(dst_profiles):
        actions.append(
            f"检测到旧浏览器 profile {src_profiles}，体积大未自动迁移；"
            "首次使用新版本需要重新登录")

    return actions


def migrate_legacy_app_dir() -> list[str]:
    """把改名前的用户级目录（``%APPDATA%\\boss-helper``）拷进新目录。

    只在**新目录还不存在**时动手。拷贝后校验关键文件，任一步失败就删掉半成品、
    把 :data:`_legacy_fallback` 指向旧目录，让程序继续用旧数据跑。
    **旧目录永不删除** —— 里面是用户真实的配置、输出与已发邮件记录。

    幂等：目标已存在即跳过，中途失败下次启动会重试，不会覆盖新数据。
    环境变量 ``BOSS_APPDATA_DIR`` 生效时整体跳过（测试/截图用独立目录，
    不该去碰真实用户的旧数据）。
    """
    global _legacy_fallback
    if not APP_DIR_MIGRATION_ENABLED:
        return []
    if (os.environ.get("BOSS_APPDATA_DIR") or "").strip():
        return []

    target = app_data_dir()
    if os.path.exists(target):
        return []

    parent = os.path.dirname(target)
    for name in LEGACY_APP_DIR_NAMES:
        legacy = os.path.join(parent, name)
        if os.path.abspath(legacy) == os.path.abspath(target):
            continue
        if not os.path.isdir(legacy):
            continue
        try:
            shutil.copytree(legacy, target)
            missing = [f for f in ("config.yaml", "secrets.dat")
                       if os.path.exists(os.path.join(legacy, f))
                       and not os.path.exists(os.path.join(target, f))]
            if missing:
                raise OSError(f"搬迁后缺少 {', '.join(missing)}")
            with open(os.path.join(target, LEGACY_MARKER), "w",
                      encoding="utf-8") as fh:
                fh.write(f"copied from {legacy}\n")
            return [f"已搬迁旧数据目录 {legacy} → {target}（旧目录保留）"]
        except OSError as exc:
            shutil.rmtree(target, ignore_errors=True)
            _legacy_fallback = legacy
            return [f"搬迁旧数据目录失败（{legacy} → {target}）：{exc}；继续使用旧目录"]
    return []
