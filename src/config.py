import os
import shutil
import sys

from src import app_paths
from src.email.guard import DEFAULT_DAILY_LIMIT, DEFAULT_MIN_INTERVAL
from src.utils import secrets_store

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
PROJECT_DIR = os.path.dirname(SCRIPT_DIR)

def _dt(fn: str, msg: str, data: dict = None, scope="config"):
    """写入 tracer 追踪日志。"""
    try:
        from server.tracer import tracer
        tracer.internal(f"config.py:{fn}", msg, data or {}, scope=scope)
    except Exception:
        pass

def _find_chrome():
    """自动检测 Chrome 路径"""
    # Windows 平台下优先尝试从注册表读取安装路径，支持自定义盘符
    if sys.platform == "win32":
        try:
            import winreg
            for hive in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
                try:
                    with winreg.OpenKey(hive, r"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\chrome.exe") as key:
                        path, _ = winreg.QueryValueEx(key, "")
                        if path and os.path.isfile(path):
                            _dt("_find_chrome", "从 Windows 注册表成功检测到 Chrome 路径", {"path": path})
                            return path
                except WindowsError:
                    continue
        except Exception as e:
            _dt("_find_chrome", "注册表检测发生异常", {"error": str(e)}, scope="error")

    _dt("_find_chrome", "注册表未检测到 Chrome，开始尝试默认路径检测")
    candidates = [
        os.path.expandvars(r"%ProgramFiles%\Google\Chrome\Application\chrome.exe"),
        os.path.expandvars(r"%ProgramFiles(x86)%\Google\Chrome\Application\chrome.exe"),
        os.path.expandvars(r"%LocalAppData%\Google\Chrome\Application\chrome.exe"),
        "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
        "/usr/bin/google-chrome", "/usr/bin/chromium-browser",
    ]
    for path in candidates:
        if os.path.isfile(path):
            _dt("_find_chrome", "从候选路径检测到 Chrome", {"path": path})
            return path
            
    res = shutil.which("chrome") or shutil.which("google-chrome") or ""
    _dt("_find_chrome", "最终检测到的 Chrome 路径", {"path": res})
    return res

def _find_edge():
    """自动检测 Edge 路径"""
    # Windows 平台下优先尝试从注册表读取安装路径，支持自定义盘符
    if sys.platform == "win32":
        try:
            import winreg
            for hive in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
                try:
                    with winreg.OpenKey(hive, r"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\msedge.exe") as key:
                        path, _ = winreg.QueryValueEx(key, "")
                        if path and os.path.isfile(path):
                            _dt("_find_edge", "从 Windows 注册表成功检测到 Edge 路径", {"path": path})
                            return path
                except WindowsError:
                    continue
        except Exception as e:
            _dt("_find_edge", "注册表检测发生异常", {"error": str(e)}, scope="error")

    _dt("_find_edge", "注册表未检测到 Edge，开始尝试默认路径检测")
    candidates = [
        os.path.expandvars(r"%ProgramFiles(x86)%\Microsoft\Edge\Application\msedge.exe"),
        os.path.expandvars(r"%ProgramFiles%\Microsoft\Edge\Application\msedge.exe"),
        os.path.expandvars(r"%LocalAppData%\Microsoft\Edge\Application\msedge.exe"),
    ]
    for path in candidates:
        if os.path.isfile(path):
            _dt("_find_edge", "从候选路径检测到 Edge", {"path": path})
            return path
            
    res = shutil.which("msedge") or ""
    _dt("_find_edge", "最终检测到的 Edge 路径", {"path": res})
    return res

# config.yaml 的位置：源码模式在项目根，打包模式在 `%APPDATA%\yunsun`。
CONFIG_PATH = app_paths.config_path()

# 打包模式首次启动：把旧 exe 目录里的用户数据搬进 `%APPDATA%`；源码模式是空操作。
# 必须早于任何配置读写。profile 太大只留提示，不在这里阻塞启动去拷。
for _migration_action in app_paths.migrate_legacy_app_dir():
    _dt("migrate_legacy_app_dir", _migration_action, scope="config")

for _migration_action in app_paths.migrate_legacy_data():
    _dt("migrate_legacy_data", _migration_action, scope="config")


# 未显式指定平台时的默认值（registry.DEFAULT_SITE 从这里取，保持单一来源）
DEFAULT_PLATFORM = "boss"


def _default_output_dir():
    """源码模式项目内 output/；打包模式 `%APPDATA%\\yunsun\\output`。

    打包后必须搬出 exe 目录：自动更新会替换整个文件夹。
    """
    return app_paths.default_output_dir()


# 上次读配置失败的原因（None = 一切正常）。
# 文件不存在是正常情况（首次运行），不算错误；只有「文件在但读不出来」才记，
# 否则用户改了配置没生效时，界面上看到的是"全部默认值"，无从查起。
_CONFIG_ERROR = None


def config_error():
    """返回上次解析 config.yaml 失败的原因，正常时为 None。"""
    return _CONFIG_ERROR


def _read_yaml():
    global _CONFIG_ERROR
    if not os.path.exists(CONFIG_PATH):
        _CONFIG_ERROR = None
        return {}
    try:
        import yaml
        with open(CONFIG_PATH, "r", encoding="utf-8") as f:
            data = yaml.safe_load(f) or {}
        _CONFIG_ERROR = None
        return data
    except Exception as exc:  # noqa: BLE001
        _CONFIG_ERROR = f"{type(exc).__name__}: {exc}"
        _dt("_read_yaml", "配置文件解析失败，改用默认值",
            {"path": CONFIG_PATH, "error": _CONFIG_ERROR}, scope="error")
        return {}


def output_base_dir() -> str:
    """输出根目录：各平台目录（output/{platform}）的父目录。

    与 load_config 里算 output_dir 用的是同一份规则，避免两处口径不一致。
    """
    output_cfg = _read_yaml().get("output", {}) or {}
    if not isinstance(output_cfg, dict):
        output_cfg = {}
    return output_cfg.get("dir", "") or _default_output_dir()


def known_platforms() -> list[str]:
    """已用到的平台名：输出目录里的子目录 + config.yaml 里自定义了输出目录的平台段。

    统计页要跨平台读事件流，所以需要知道有哪些平台；不引适配器注册表，
    避免下层模块依赖上层的适配器。
    """
    names = set()
    base = output_base_dir()
    try:
        for entry in os.listdir(base):
            if os.path.isdir(os.path.join(base, entry)):
                names.add(entry)
    except OSError:
        pass
    for name, section in (_read_yaml() or {}).items():
        if isinstance(section, dict) and section.get("output_dir"):
            names.add(name)
    return sorted(names)


def platform_output_dir(platform: str) -> str:
    """某平台的输出目录。与 load_config 里的算法保持一致。"""
    cfg = _read_yaml()
    output_cfg = cfg.get("output", {}) or {}
    if not isinstance(output_cfg, dict):
        output_cfg = {}
    base_output = output_cfg.get("dir", "") or _default_output_dir()
    output_dir = os.path.join(base_output, platform)
    platform_cfg = cfg.get(platform)
    if isinstance(platform_cfg, dict):
        platform_output = platform_cfg.get("output_dir", "")
        if platform_output:
            output_dir = (platform_output if os.path.isabs(platform_output)
                          else os.path.join(app_paths.data_root(), platform_output))
    return output_dir


def platform_of_output_file(path: str) -> str | None:
    """从输出目录里的文件路径反推平台名（output/{platform}/x.json → {platform}）。

    先按各平台已配置的输出目录逐个比对（config.yaml 可能把某平台的输出
    指到别处），再退回按 output/ 的一级子目录判断。取不到返回 None。
    """
    if not path:
        return None
    target = os.path.abspath(path)
    for name in known_platforms():
        out = os.path.abspath(platform_output_dir(name))
        if target.startswith(out + os.sep):
            return name
    base = os.path.abspath(output_base_dir())
    if target.startswith(base + os.sep):
        rest = target[len(base) + 1:].replace("\\", "/")
        return rest.split("/", 1)[0] or None
    return None


def load_config(browser_type="chrome", platform=None):
    """加载 config.yaml，缺失项用默认值。

    运行资源按 ``platform + browser_type`` 隔离。迁移期 BOSS 继续沿用
    旧的 profile 与端口文件，避免已登录状态失效。
    """
    platform = (platform or DEFAULT_PLATFORM).strip() or DEFAULT_PLATFORM
    cfg = _read_yaml()

    # 根据浏览器类型决定默认值
    if browser_type == "edge":
        default_path = _find_edge()
        legacy_profile_name = "edge_profile"
    else:
        default_path = _find_chrome()
        legacy_profile_name = "chrome_profile"

    browser_cfg = cfg.get(browser_type, cfg.get("chrome", {})) # 兼容旧版 chrome 配置项
    output_cfg = cfg.get("output", {})

    # 平台段（如 zhaopin:）可单独覆盖浏览器 / profile / 输出 / 端口。
    # BOSS 没有 boss: 段，行为保持原样。
    platform_cfg = cfg.get(platform)
    if not isinstance(platform_cfg, dict):
        platform_cfg = {}

    base_output = output_cfg.get("dir", "") or _default_output_dir()
    output_dir = os.path.join(base_output, platform)
    platform_output = platform_cfg.get("output_dir", "")
    if platform_output:
        # 绝对路径直接用；相对路径基于用户数据根目录
        output_dir = (platform_output if os.path.isabs(platform_output)
                      else os.path.join(app_paths.data_root(), platform_output))
    try:
        os.makedirs(output_dir, exist_ok=True)
    except Exception as exc:  # noqa: BLE001
        # 目录建不出来时采集会在写文件那一步失败，报错位置离原因很远，这里先留痕
        _dt("load_config", "输出目录创建失败", {"dir": output_dir, "error": str(exc)}, scope="error")

    browser_path = platform_cfg.get("path", "") or browser_cfg.get("path", "") or default_path

    # BOSS 的登录态在 profiles/<browser>_profile 里，必须继续认老目录
    explicit_profile = platform_cfg.get("profile_dir", "") or browser_cfg.get("profile_dir", "")
    if explicit_profile:
        # 相对路径按用户数据根解析（与 output_dir / port_file 同一口径）。
        # 不能把相对路径原样交给浏览器：Edge 不认相对的 --user-data-dir，会退回
        # 默认 profile；用户自己的 Edge 正开着时就直接「在现有会话中打开」然后退出，
        # 调试端口永远起不来，采集只会报「Edge 启动失败」。
        profile_dir = (explicit_profile if os.path.isabs(explicit_profile)
                       else os.path.join(app_paths.data_root(), explicit_profile))
    elif platform == DEFAULT_PLATFORM:
        profile_dir = os.path.join(app_paths.profiles_root(), legacy_profile_name)
    else:
        profile_dir = os.path.join(app_paths.profiles_root(), platform, browser_type)

    platform_port = platform_cfg.get("port_file", "")
    if platform_port:
        port_file = (platform_port if os.path.isabs(platform_port)
                     else os.path.join(app_paths.data_root(), platform_port))
    else:
        port_file = app_paths.runtime_file(f".cdp_port_{platform}_{browser_type}")
    port_files = [port_file]
    legacy_tracking = None
    if platform == DEFAULT_PLATFORM:
        port_files.append(app_paths.runtime_file(f".cdp_port_{browser_type}"))
        legacy_tracking = os.path.join(base_output, "tracking.json")

    _dt("load_config", "已加载配置", {
        "browser_type": browser_type,
        "platform": platform,
        "config_path_val": browser_cfg.get("path", ""),
        "resolved_path": browser_path
    })

    return {
        "browser_path": browser_path,
        "platform": platform,
        "profile_dir": profile_dir,
        "output_dir": output_dir,
        "tracking_file": os.path.join(output_dir, "tracking.json"),
        "legacy_tracking_file": legacy_tracking,
        "port_file": port_file,
        "port_files": port_files,
        # 二级平台禁止扫 9222-9229，避免接到别的浏览器
        "allow_port_scan": platform == DEFAULT_PLATFORM,
        "humanize": cfg.get("humanize", {}),
    }


def save_config(browser_type="chrome", browser_path=None, output_dir=None):
    """把浏览器路径 / 输出目录写回 config.yaml（仅更新传入的非空项）。"""
    _dt("save_config", "收到保存配置请求", {
        "browser_type": browser_type,
        "browser_path": browser_path,
        "output_dir": output_dir
    })
    try:
        import yaml  # noqa: F401  （确认可用；实际写入在 _atomic_write_config）
    except Exception as e:
        _dt("save_config", "导入 yaml 失败", {"error": str(e)}, scope="error")
        return False
    cfg = _read_yaml()
    if _read_failed_but_nonempty():
        _dt("save_config", "配置解析失败，放弃写入以免覆盖丢段", scope="error")
        return False
    if browser_path is not None:
        cfg.setdefault(browser_type, {})["path"] = browser_path
        _dt("save_config", f"已更新 {browser_type} 路径配置", {"path": browser_path})
    if output_dir:
        cfg.setdefault("output", {})["dir"] = output_dir
        _dt("save_config", "已更新输出目录配置", {"dir": output_dir})
    if _atomic_write_config(cfg):
        _dt("save_config", "成功写入 config.yaml")
        return True
    return False


# ── StartParams 持久化 ──────────────────────────────────────────────────────────
#
# 按平台分段存：``start_params: {boss: {...}, xhs: {...}, zhaopin: {...}}``。
# 旧格式是单段扁平字典（和平台无关，只有一份），读到时按「最后用的平台」
# （``site`` 字段）迁移成新格式，不丢任何已填的值；迁移写回文件，只发生一次。

# 允许持久化的字段。既是写入白名单，也是判断「单段旧格式」的依据：
# 新格式的键是平台名，不会命中这些参数名。
START_PARAM_KEYS = {
    "count", "browser_type", "site", "safe_mode", "fast", "speed", "new_chrome",
    "tag", "keyword_search", "query", "city_code", "city_name",
    "salary_min", "salary_max", "tag_sync", "onboarding_completed",
    "job_type", "degrees", "experience", "salary_fuzzy",
}

START_PARAM_DEFAULTS = {
    "count": 20,
    "browser_type": "chrome",
    "site": DEFAULT_PLATFORM,
    "safe_mode": True,
    "fast": False,
    "speed": "slow",
    "new_chrome": False,
    "tag": None,
    "keyword_search": True,
    "query": "",
    "city_code": None,
    "city_name": None,
    "salary_min": None,
    "salary_max": None,
    "tag_sync": True,
    "onboarding_completed": False,
    "job_type": "",
    "degrees": [],
    "experience": [],
    "salary_fuzzy": False,
}


def _read_failed_but_nonempty() -> bool:
    """上次 ``_read_yaml()`` 解析失败，但文件其实有内容 —— 不能拿它当 ``{}`` 覆写。

    ``_read_yaml()`` 出错时返回 ``{}``（读失败不能把整个程序拖垮）。但保存函数
    若拿这个 ``{}`` 当底稿、只填自己那段再写回，就会把 ai/email/xhs 等段全冲掉，
    只剩本次那段。所以在每次「读-改-写」写回前先查这个：文件存在且有字节、却
    解析失败 —— 宁可放弃这次写入，也不能静默丢配置。
    """
    try:
        if not os.path.exists(CONFIG_PATH):
            return False
        if os.path.getsize(CONFIG_PATH) == 0:
            return False
    except OSError:
        return False
    return config_error() is not None


def _atomic_write_config(cfg: dict) -> bool:
    """原子写 config.yaml：先写临时文件再 ``os.replace``。

    并发场景下，直接 ``open(CONFIG_PATH,'w')`` 会先截断文件 —— 另一个进程/线程
    此刻读到空或半截内容，解析失败返回 ``{}``，接着一次保存就把配置冲没了。
    写成同名临时文件再 rename，读的人要么看到旧版、要么看到新版，不会看到半截。
    """
    try:
        import yaml
        os.makedirs(os.path.dirname(CONFIG_PATH) or ".", exist_ok=True)
        tmp = CONFIG_PATH + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            yaml.safe_dump(cfg, f, allow_unicode=True, sort_keys=False)
        os.replace(tmp, CONFIG_PATH)
        return True
    except Exception as exc:  # noqa: BLE001
        _dt("_atomic_write_config", "写配置失败", {"error": str(exc)}, scope="error")
        return False


def _write_yaml(cfg: dict) -> bool:
    """整份配置写回 config.yaml（原子写）。"""
    return _atomic_write_config(cfg)


def _start_params_by_platform(cfg: dict) -> tuple[dict, bool]:
    """把 ``start_params`` 归一成 ``{platform: params}``。

    返回 ``(section, migrated)``：``migrated=True`` 表示读到的是旧单段格式，
    已就地转成按平台分段（尚未写回文件，由调用方决定是否落盘）。
    """
    section = cfg.get("start_params")
    if not isinstance(section, dict) or not section:
        return {}, False
    # 顶层出现任一参数名 = 旧单段格式。新格式的键是平台名（boss/xhs/...）。
    if any(k in START_PARAM_KEYS for k in section):
        owner = str(section.get("site") or DEFAULT_PLATFORM).strip() or DEFAULT_PLATFORM
        return {owner: dict(section)}, True
    return section, False


def load_start_params(platform: str | None = None) -> dict:
    """读取某平台的运行参数，缺失字段用默认值。不传平台时用默认平台。"""
    name = str(platform or DEFAULT_PLATFORM).strip() or DEFAULT_PLATFORM
    cfg = _read_yaml()
    section, migrated = _start_params_by_platform(cfg)
    if migrated:
        # 迁移只做一次：把新格式写回文件，下次读到就是分段的了。
        cfg["start_params"] = section
        _write_yaml(cfg)
    saved = section.get(name)
    if not isinstance(saved, dict):
        saved = {}
    result = dict(START_PARAM_DEFAULTS)
    result["site"] = name
    for k, v in saved.items():
        if k in result:
            result[k] = v
    # 旧配置没有 speed：按 fast / safe_mode 推导，避免老用户升级后被强制改回慢速
    if "speed" not in saved:
        result["speed"] = "fast" if (saved.get("fast") or saved.get("safe_mode") is False) else "slow"
    return result


def save_start_params(params: dict, platform: str | None = None) -> bool:
    """把某平台的运行参数写入 config.yaml，其他平台段原样保留。"""
    try:
        import yaml  # noqa: F401  （确认 yaml 可用，实际写入在 _write_yaml）
    except Exception:
        return False
    name = str(platform or DEFAULT_PLATFORM).strip() or DEFAULT_PLATFORM
    cfg = _read_yaml()
    if _read_failed_but_nonempty():
        # 读失败还写 = 拿 {} 当底稿，只留 start_params，把 ai/email/xhs 冲掉
        _dt("save_start_params", "配置解析失败，放弃写入以免覆盖丢段", scope="error")
        return False
    section, _ = _start_params_by_platform(cfg)
    section[name] = {k: v for k, v in params.items() if k in START_PARAM_KEYS}
    cfg["start_params"] = section
    return _write_yaml(cfg)


def save_ai_resumes(entries: list, default_resume: str | None = None) -> bool:
    """把简历库写回 ``config.yaml`` 的 ``ai`` 段（其余段原样保留）。

    只动 ``ai.resumes`` / ``ai.default_resume`` 两个键：``ai`` 段里还有凭据、
    阈值和计时参数，整段重写会把这次没传的键一起抹掉。

    ``path`` 不存在的条目照样保存——用户可能先录进去再去放文件；
    存不存在是**读的时候**现查（``exists`` 字段），不写进配置，否则配置里
    又多一份会过期的真相。
    """
    try:
        import yaml  # noqa: F401
    except Exception:
        return False
    cfg = _read_yaml()
    if _read_failed_but_nonempty():
        _dt("save_ai_resumes", "配置解析失败，放弃写入以免覆盖丢段", scope="error")
        return False
    ai_cfg = cfg.get("ai")
    if not isinstance(ai_cfg, dict):
        ai_cfg = {}
    rows = []
    for entry in entries or []:
        if not isinstance(entry, dict):
            continue
        path = str(entry.get("path") or "").strip()
        if not path:
            continue
        rows.append({
            "label": str(entry.get("label") or "").strip() or os.path.basename(path),
            "path": path,
            "keywords": [str(k).strip() for k in (entry.get("keywords") or []) if str(k).strip()],
        })
    labels = [row["label"] for row in rows]
    wanted = (default_resume or "").strip() or str(ai_cfg.get("default_resume") or "").strip()
    ai_cfg["resumes"] = rows
    ai_cfg["default_resume"] = wanted if wanted in labels else (labels[0] if labels else "")
    cfg["ai"] = ai_cfg
    return _atomic_write_config(cfg)


# 提供一个便捷函数来获取配置，而不是直接导出静态 CONFIG
def get_config(browser_type="chrome", platform=None):
    return load_config(browser_type, platform=platform)

# 默认导出 chrome 配置以保持向后兼容
CONFIG = get_config("chrome")


def load_apply_config() -> dict:
    """投递开关。默认全关：任何不可逆动作都必须由用户显式打开。

    ``enabled`` 允许点「立即投递」，``send_message`` 允许进聊天后发消息；
    两个都开才走 ``apply_then_chat``。``daily_limit`` 0 表示不限。
    """
    raw = _read_yaml().get("apply") or {}
    if not isinstance(raw, dict):
        raw = {}
    try:
        daily_limit = int(raw.get("daily_limit", 0) or 0)
    except (TypeError, ValueError):
        daily_limit = 0
    return {
        "enabled": bool(raw.get("enabled", False)),
        "send_message": bool(raw.get("send_message", False)),
        "daily_limit": daily_limit,
    }


# ── AI 凭据三层解析 ────────────────────────────────────────────────────────────
#
# 优先级：环境变量 BOSS_AI_* > DPAPI 加密的 secrets.dat > config.yaml 的 ai 段。
# **整层取一**：命中哪一层就整层用它的 provider/base_url/api_key/model，
# 不跨层拼装——把别家的 base_url 和这家的 key 拼在一起，那个组合没人验证过。
# 决策见 docs/adr/0005-user-supplied-ai-credentials.md。

# 一层里要一起取的凭据字段
_AI_LAYER_FIELDS = ("provider", "base_url", "api_key", "model")

# 一层里这些字段全空 = 这一层不存在
_AI_CREDENTIAL_FIELDS = ("base_url", "api_key", "model")


def _ai_env_layer() -> dict | None:
    """环境变量层。``BOSS_AI_*`` 一个都没设时这一层不存在（返回 None）。

    环境变量没有 provider 这个概念，那一项留空由界面兜底。
    """
    layer = {
        "provider": "",
        "base_url": (os.environ.get("BOSS_AI_BASE_URL") or "").strip(),
        "api_key": (os.environ.get("BOSS_AI_API_KEY") or "").strip(),
        "model": (os.environ.get("BOSS_AI_MODEL") or "").strip(),
    }
    if not any(layer[k] for k in _AI_CREDENTIAL_FIELDS):
        return None
    layer["ack_privacy"] = False
    return layer


def _ai_secrets_layer() -> dict | None:
    """加密存储层。文件不存在 / 解不开 → 这一层不存在（等于没配，不是错误）。"""
    data = secrets_store.load_secrets()
    layer = {
        "provider": str(data.get("provider") or "").strip(),
        "base_url": str(data.get("base_url") or "").strip(),
        "api_key": str(data.get("api_key") or "").strip(),
        "model": str(data.get("model") or "").strip(),
    }
    if not any(layer[k] for k in _AI_CREDENTIAL_FIELDS):
        return None
    layer["ack_privacy"] = bool(data.get("ack_privacy", False))
    return layer


def _ai_file_layer(raw: dict) -> dict | None:
    """config.yaml 的 ``ai`` 段（明文）。凭据三项全空时这一层不存在。"""
    layer = {
        "provider": str(raw.get("provider") or "").strip(),
        "base_url": str(raw.get("base_url") or "").strip(),
        "api_key": str(raw.get("api_key") or "").strip(),
        "model": str(raw.get("model") or "").strip(),
    }
    if not any(layer[k] for k in _AI_CREDENTIAL_FIELDS):
        return None
    layer["ack_privacy"] = bool(raw.get("ack_privacy", False))
    return layer


def resolve_ai_credentials(raw: dict | None = None) -> tuple[dict, str]:
    """三层取一，返回 ``(凭据字段, 来源)``；来源取 env / secrets / file / none。

    ``raw`` 是 config.yaml 的 ``ai`` 段（调用方已经读好了就传进来，省一次 IO）。
    """
    if raw is None:
        raw = (_read_yaml().get("ai") or {})
    if not isinstance(raw, dict):
        raw = {}
    for source, layer in (("env", _ai_env_layer()),
                          ("secrets", _ai_secrets_layer()),
                          ("file", _ai_file_layer(raw))):
        if layer:
            return layer, source
    empty = {k: "" for k in _AI_LAYER_FIELDS}
    empty["ack_privacy"] = False
    return empty, "none"


def load_ai_config() -> dict:
    """AI 筛选 / 招呼语配置。

    密钥走三层优先级：环境变量 ``BOSS_AI_*`` > 加密的 ``secrets.dat`` >
    ``config.yaml`` 的 ``ai`` 段，整层取一不交叉拼装。返回值里的 ``source``
    说明这次用的是哪一层（``env`` / ``secrets`` / ``file`` / ``none``），
    界面靠它决定显示什么，排查「为什么我的 key 没生效」也靠它。

    凭据以外的字段（timeout、简历库、筛选阈值…）仍从 config.yaml 读，与来源无关。
    """
    raw = (_read_yaml().get("ai") or {})
    if not isinstance(raw, dict):
        raw = {}
    layer, source = resolve_ai_credentials(raw)
    if source in ("file", "none"):
        # 加密存储没被用上时才可能有线索：文件坏了 / 换机器解不开
        reason = secrets_store.last_error()
        if reason:
            _dt("load_ai_config", "加密存储不可用，已降级", {"reason": reason}, scope="error")
    resume_path = raw.get("resume_path") or os.path.join(app_paths.data_root(), "resume.md")
    if not os.path.isabs(resume_path):
        resume_path = os.path.join(app_paths.data_root(), resume_path)
    return {
        "enabled": bool(raw.get("enabled", False)),
        "provider": layer["provider"],
        "base_url": layer["base_url"],
        "api_key": layer["api_key"],
        "model": layer["model"],
        "ack_privacy": layer["ack_privacy"],
        "source": source,
        "timeout": float(raw.get("timeout", 90)),
        "temperature": float(raw.get("temperature", 0.3)),
        "concurrency": int(raw.get("concurrency", 4)),
        "resume_path": resume_path,
        "resumes": raw.get("resumes") or [],
        "default_resume": raw.get("default_resume") or "",
        "min_score": int(raw.get("min_score", 60)),
        "daily_limit": int(raw.get("daily_limit", 0)),  # 0 = 不限制
        "max_inactive_days": int(raw.get("max_inactive_days", 3)),
        "fill_gap_min": float(raw.get("fill_gap_min", 8.0)),
        "fill_gap_max": float(raw.get("fill_gap_max", 15.0)),
        "fill_settle": float(raw.get("fill_settle", 2.5)),
        "auto_after_collect": str(raw.get("auto_after_collect", "off")).lower(),
    }


# 邮件设置里哪些键进 config.yaml。授权码不在这里 —— 它只进加密存储。
EMAIL_FILE_KEYS = ("user", "sender_name", "github", "host", "port", "use_tls",
                   "demo_video", "showcase_image")


def save_email_settings(fields: dict) -> dict:
    """把邮件设置写回 ``config.yaml`` 的 ``email`` 段（其余段原样保留）。

    只写 ``fields`` 里给了的键 —— 没传的不动，避免把这次没碰的配置抹掉。
    授权码不经过这里：它只进 ``secrets.dat``（DPAPI），见 ``secrets_store``。

    代价：``yaml.safe_dump`` 会把文件里的注释抹掉。这是既有取舍
    （``save_ai_resumes`` 同样如此），改单个键不 round-trip 整个文件做不到，
    因为 PyYAML 没有保留注释的能力。
    """
    import yaml

    written: dict = {}
    for key in EMAIL_FILE_KEYS:
        if key in (fields or {}):
            written[key] = fields[key]

    try:
        cfg = _read_yaml() or {}
    except Exception as exc:  # noqa: BLE001
        raise RuntimeError(f"读 config.yaml 失败: {exc}") from exc
    if _read_failed_but_nonempty():
        raise RuntimeError("config.yaml 解析失败，放弃写入以免覆盖丢段")
    if not isinstance(cfg, dict):
        cfg = {}
    section = cfg.get("email")
    section = dict(section) if isinstance(section, dict) else {}
    section.update(written)
    cfg["email"] = section

    try:
        os.makedirs(os.path.dirname(CONFIG_PATH), exist_ok=True)
        tmp = CONFIG_PATH + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            yaml.safe_dump(cfg, f, allow_unicode=True, sort_keys=False)
        os.replace(tmp, CONFIG_PATH)
    except OSError as exc:
        raise RuntimeError(f"写 config.yaml 失败: {exc}") from exc
    return written


def load_email_config() -> dict:
    """邮件通道配置（ADR-0009）。

    凭据走和 AI 同一套三层优先级：环境变量 ``BOSS_SMTP_*`` > 加密的
    ``secrets.dat`` 的 ``smtp`` 段 > ``config.yaml`` 的 ``email`` 段。
    **整层取一**：命中哪一层就整层用它的 host/port/user/password/use_tls，
    不跨层拼装。层的存在判定是 ``host`` / ``user`` / ``password`` 三项全空
    （任何一项有值就算这一层存在）。

    ``sender_name`` 是展示字段不是凭据：取选中层的值，为空时回落
    ``config.yaml`` 的 ``email.sender_name``；``github`` 永远只从 ``email``
    段读。``daily_limit`` / ``min_interval`` 也永远只从 ``email`` 段读，
    非法值回落默认值（默认值在 :mod:`src.email.guard`，单一来源）。
    ``mailbox_url`` 由选中层的 ``user`` 域名推出（qq / 163 / 126 / gmail），
    前端发完信跳过去；不认识的域名给空串。

    返回值里的 ``source`` 说明这次用的是哪一层（``env`` / ``secrets`` /
    ``file`` / ``none``）。密码只出现在返回值里，**不打印、不进 tracer**。
    """
    raw = _read_yaml().get("email") or {}
    if not isinstance(raw, dict):
        raw = {}
    layer, source = _resolve_smtp_credentials(raw)
    if source in ("file", "none"):
        # 加密存储没被用上时才可能有线索：文件坏了 / 换机器解不开
        reason = secrets_store.last_error()
        if reason:
            _dt("load_email_config", "加密存储不可用，已降级", {"reason": reason}, scope="error")
    sender_name = str(layer.get("sender_name") or "").strip() \
        or str(raw.get("sender_name") or "").strip()
    return {
        "host": layer["host"],
        "port": layer["port"],
        "user": layer["user"],
        "password": layer["password"],
        "use_tls": layer["use_tls"],
        "sender_name": sender_name,
        "github": str(raw.get("github") or "").strip(),
        # 固定的作品演示素材：所有邮件通用，只从 config 的 email 段读
        "demo_video": str(raw.get("demo_video") or "").strip(),
        "showcase_image": str(raw.get("showcase_image") or "").strip(),
        "daily_limit": _email_int(raw.get("daily_limit"), DEFAULT_DAILY_LIMIT),
        "min_interval": _email_int(raw.get("min_interval"), DEFAULT_MIN_INTERVAL),
        "mailbox_url": _mailbox_url(layer["user"]),
        "source": source,
    }


# 常见邮箱服务商的网页版地址。前端发完信后跳到那里，用户不用自己找入口。
_MAILBOX_URLS = {
    "qq.com": "https://mail.qq.com/",
    "163.com": "https://mail.163.com/",
    "126.com": "https://mail.126.com/",
    "gmail.com": "https://mail.google.com/",
}


def _mailbox_url(user: str) -> str:
    """按发件邮箱域名给出网页版地址；不认识的域名返回空串。

    只做精确域名匹配：``mail.qq.com`` 这类子域、企业邮箱都不猜，
    前端拿空串就不显示「去邮箱查看」入口，比跳到错的地址好。
    """
    address = str(user or "").strip().lower()
    if "@" not in address:
        return ""
    domain = address.rsplit("@", 1)[-1].strip()
    return _MAILBOX_URLS.get(domain, "")


# ── SMTP 凭据三层解析（与 AI 凭据同一套形状） ────────────────────────────────
#
# 优先级：环境变量 BOSS_SMTP_* > DPAPI 加密的 secrets.dat 的 smtp 段 >
# config.yaml 的 email 段。**整层取一**：命中哪一层就整层用它的 host/port/
# user/password/use_tls，不跨层拼装。约束见 docs/adr/0009-xiaohongshu-email-channel.md
# 第 3 节与 docs/subsystems/email-send.md。

# 一层里这些字段全空 = 这一层不存在
_SMTP_CREDENTIAL_FIELDS = ("host", "user", "password")

# 默认值写在这里，config.yaml 只做覆盖
SMTP_DEFAULT_PORT = 465
SMTP_DEFAULT_USE_TLS = True


def _email_int(value, default: int) -> int:
    """把配置里的数字字段转成 int；非法类型 / 空值回落默认。"""
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _email_bool(value, default: bool) -> bool:
    """把配置里的布尔字段转成 bool；认不出的写法回落默认。"""
    if isinstance(value, bool):
        return value
    if value is None:
        return default
    text = str(value).strip().lower()
    if text in ("1", "true", "yes", "on"):
        return True
    if text in ("0", "false", "no", "off"):
        return False
    return default


def _email_port(value) -> int:
    """端口：非法值（越界 / 非数字）回落默认 465。"""
    port = _email_int(value, SMTP_DEFAULT_PORT)
    if port <= 0 or port > 65535:
        return SMTP_DEFAULT_PORT
    return port


def _smtp_env_layer() -> dict | None:
    """环境变量层。``BOSS_SMTP_HOST/USER/PASSWORD`` 全空时这一层不存在。"""
    layer = {
        "host": (os.environ.get("BOSS_SMTP_HOST") or "").strip(),
        "port": _email_port(os.environ.get("BOSS_SMTP_PORT")),
        "user": (os.environ.get("BOSS_SMTP_USER") or "").strip(),
        "password": (os.environ.get("BOSS_SMTP_PASSWORD") or "").strip(),
        "use_tls": _email_bool(os.environ.get("BOSS_SMTP_USE_TLS"), SMTP_DEFAULT_USE_TLS),
        "sender_name": (os.environ.get("BOSS_SMTP_SENDER_NAME") or "").strip(),
    }
    if not any(layer[k] for k in _SMTP_CREDENTIAL_FIELDS):
        return None
    return layer


def _smtp_secrets_layer() -> dict | None:
    """加密存储层。文件不存在 / 没有 smtp 段 / 解不开 → 这一层不存在。"""
    data = secrets_store.load_secrets()
    smtp = data.get("smtp")
    if not isinstance(smtp, dict):
        return None
    layer = {
        "host": str(smtp.get("host") or "").strip(),
        "port": _email_port(smtp.get("port")),
        "user": str(smtp.get("user") or "").strip(),
        "password": str(smtp.get("password") or "").strip(),
        "use_tls": _email_bool(smtp.get("use_tls"), SMTP_DEFAULT_USE_TLS),
        "sender_name": str(smtp.get("sender_name") or "").strip(),
    }
    if not any(layer[k] for k in _SMTP_CREDENTIAL_FIELDS):
        return None
    return layer


def _smtp_file_layer(raw: dict) -> dict | None:
    """config.yaml 的 ``email`` 段（明文）。凭据三项全空时这一层不存在。"""
    layer = {
        "host": str(raw.get("host") or "").strip(),
        "port": _email_port(raw.get("port")),
        "user": str(raw.get("user") or "").strip(),
        "password": str(raw.get("password") or "").strip(),
        "use_tls": _email_bool(raw.get("use_tls"), SMTP_DEFAULT_USE_TLS),
        "sender_name": str(raw.get("sender_name") or "").strip(),
    }
    if not any(layer[k] for k in _SMTP_CREDENTIAL_FIELDS):
        return None
    return layer


def _resolve_smtp_credentials(raw: dict) -> tuple[dict, str]:
    """三层取一，返回 ``(SMTP 凭据字段, 来源)``；来源取 env / secrets / file / none。

    ``raw`` 是 config.yaml 的 ``email`` 段（调用方已经读好了就传进来）。
    """
    for source, layer in (("env", _smtp_env_layer()),
                          ("secrets", _smtp_secrets_layer()),
                          ("file", _smtp_file_layer(raw))):
        if layer:
            return layer, source
    return {
        "host": "",
        "port": SMTP_DEFAULT_PORT,
        "user": "",
        "password": "",
        "use_tls": SMTP_DEFAULT_USE_TLS,
        "sender_name": "",
    }, "none"
