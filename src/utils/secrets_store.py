"""AI 与 SMTP 凭据的加密落盘（Windows DPAPI）。

密钥不落项目目录、不进仓库：加密后写到 ``%APPDATA%\\boss-helper\\secrets.dat``
（``APPDATA`` 取不到时回退 ``~/.config/boss-helper/``）。加密走 DPAPI 的
``CryptProtectData``，密文绑当前机器 + 当前账户，拷到别的机器必然解不开。

文件里有两段：AI 凭据（``provider`` / ``base_url`` / ``api_key`` / ``model`` /
``ack_privacy``）和 SMTP 凭据（``smtp`` 子对象，见 :data:`SMTP_FIELDS`）。
没有 SMTP 段时 ``load_secrets()`` 的返回值里不含 ``smtp`` 键。

**解不开 / 文件坏了 / JSON 坏了都等于「没配」**：``load_secrets()`` 一律返回
``{}``，不把 DPAPI 的错误码抛给调用方（ADR-0005、docs/subsystems/ai-credentials.md）。

只依赖标准库。不 import requests / src.ai / server —— 测试连接是 server 的事，
这一层只管存取。
"""
import ctypes
import json
import os
import sys
import tempfile

# 不弹任何 UI：后台进程弹窗会卡住，失败时直接返回错误码由调用方处理
CRYPTPROTECT_UI_FORBIDDEN = 0x01

# 文件头：一眼分辨「这是本模块写的文件」，也挡住把别的文件当密文硬解
_MAGIC = b"BHSEC1\n"

# 只认这几个字段，避免调用方的临时字段被写进磁盘
SECRET_FIELDS = ("provider", "base_url", "api_key", "model", "ack_privacy")

# SMTP 段的已知字段。port / use_tls 保留原类型（int / bool），不做字符串强转。
SMTP_FIELDS = ("host", "port", "user", "password", "use_tls", "sender_name")

# 最近一次读取失败的原因。load_secrets 不抛异常，调用方（load_ai_config）
# 需要线索排查「为什么我的 key 没生效」时读它。
_last_error = ""


class _DataBlob(ctypes.Structure):
    """DPAPI 的 DATA_BLOB。

    不用 ``ctypes.wintypes``：那个模块在非 Windows 上 import 就报错，
    而这层在 CI 上仍要能被 import（测试替换加解密实现）。
    """

    _fields_ = [("cbData", ctypes.c_uint32),
                ("pbData", ctypes.POINTER(ctypes.c_char))]


_crypt32 = None
_kernel32 = None


def _win_dlls():
    """惰性加载 crypt32 / kernel32；非 Windows 返回 (None, None)。"""
    global _crypt32, _kernel32
    if _crypt32 is not None or sys.platform != "win32":
        return _crypt32, _kernel32
    crypt32 = ctypes.WinDLL("crypt32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

    blob_p = ctypes.POINTER(_DataBlob)
    crypt32.CryptProtectData.argtypes = [
        blob_p, ctypes.c_wchar_p, ctypes.c_void_p, ctypes.c_void_p,
        ctypes.c_void_p, ctypes.c_uint32, blob_p,
    ]
    crypt32.CryptProtectData.restype = ctypes.c_bool
    crypt32.CryptUnprotectData.argtypes = [
        blob_p, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p,
        ctypes.c_void_p, ctypes.c_uint32, blob_p,
    ]
    crypt32.CryptUnprotectData.restype = ctypes.c_bool
    kernel32.LocalFree.argtypes = [ctypes.c_void_p]
    kernel32.LocalFree.restype = ctypes.c_void_p

    _crypt32, _kernel32 = crypt32, kernel32
    return _crypt32, _kernel32


def _protect(plain: bytes) -> bytes:
    """用 DPAPI 加密（绑当前机器 + 当前账户）。失败抛 OSError。"""
    crypt32, kernel32 = _win_dlls()
    if crypt32 is None:
        raise OSError("DPAPI 只在 Windows 上可用，当前系统无法加密保存密钥")
    if not plain:
        raise OSError("不能加密空内容")
    buf = ctypes.create_string_buffer(plain, len(plain))
    blob_in = _DataBlob(len(plain), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char)))
    blob_out = _DataBlob()
    ok = crypt32.CryptProtectData(ctypes.byref(blob_in), "boss-helper", None, None,
                                  None, CRYPTPROTECT_UI_FORBIDDEN,
                                  ctypes.byref(blob_out))
    if not ok:
        raise OSError(f"CryptProtectData 失败，错误码 {ctypes.get_last_error()}")
    try:
        return ctypes.string_at(blob_out.pbData, blob_out.cbData)
    finally:
        kernel32.LocalFree(blob_out.pbData)


def _unprotect(blob: bytes) -> bytes:
    """用 DPAPI 解密。换机器 / 换账户 / 内容被改过都会失败并抛 OSError。"""
    crypt32, kernel32 = _win_dlls()
    if crypt32 is None:
        raise OSError("DPAPI 只在 Windows 上可用，当前系统无法解密密钥")
    if not blob:
        raise OSError("密文为空")
    buf = ctypes.create_string_buffer(blob, len(blob))
    blob_in = _DataBlob(len(blob), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char)))
    blob_out = _DataBlob()
    ok = crypt32.CryptUnprotectData(ctypes.byref(blob_in), None, None, None, None,
                                    CRYPTPROTECT_UI_FORBIDDEN,
                                    ctypes.byref(blob_out))
    if not ok:
        raise OSError(f"CryptUnprotectData 失败，错误码 {ctypes.get_last_error()}")
    try:
        return ctypes.string_at(blob_out.pbData, blob_out.cbData)
    finally:
        kernel32.LocalFree(blob_out.pbData)


def _secrets_dir() -> str:
    """存储目录。``%APPDATA%`` 在精简系统上可能没定义，那时回退 ``~/.config``。"""
    appdata = (os.environ.get("APPDATA") or "").strip()
    if appdata:
        return os.path.join(appdata, "boss-helper")
    return os.path.join(os.path.expanduser("~"), ".config", "boss-helper")


def secrets_path() -> str:
    """``secrets.dat`` 的完整路径。每次调用现算，测试可改 APPDATA 或替换本函数。"""
    return os.path.join(_secrets_dir(), "secrets.dat")


def last_error() -> str:
    """最近一次 ``load_secrets()`` 失败的原因，正常读到内容时为空串。"""
    return _last_error


def _set_error(reason: str) -> dict:
    global _last_error
    _last_error = reason
    return {}


def load_secrets() -> dict:
    """读加密存储，返回 ``{provider, base_url, api_key, model, ack_privacy}``。

    文件不存在 / 不是本模块写的 / 解不开 / JSON 坏 / 顶层不是对象 → ``{}``，
    **不抛异常**：解不开的存储等于没配，调用方静默降级到下一层即可。
    """
    global _last_error
    _last_error = ""
    path = secrets_path()
    try:
        with open(path, "rb") as f:
            raw = f.read()
    except FileNotFoundError:
        return {}
    except OSError as exc:
        return _set_error(f"读取 {path} 失败：{exc}")
    if not raw.startswith(_MAGIC):
        return _set_error(f"{path} 不是本模块写的文件，已忽略")
    try:
        plain = _unprotect(raw[len(_MAGIC):])
        data = json.loads(plain.decode("utf-8"))
    except Exception as exc:  # 换机器 / 换账户 / 文件被改过都会走到这里
        return _set_error(f"{path} 解不开，按未配置处理：{exc}")
    if not isinstance(data, dict):
        return _set_error(f"{path} 内容不是 JSON 对象，已忽略")
    result = {k: data[k] for k in SECRET_FIELDS if k in data}
    smtp = data.get("smtp")
    if isinstance(smtp, dict):
        # 没有 SMTP 段时不给这个键：调用方靠 `"smtp" in data` 判断有没有配过
        result["smtp"] = {k: smtp[k] for k in SMTP_FIELDS if k in smtp}
    return result


def save_secrets(data: dict) -> None:
    """加密写入。原子写：先落临时文件再 ``os.replace``，中途崩不会留半个文件。"""
    payload = {
        "provider": str((data or {}).get("provider") or ""),
        "base_url": str((data or {}).get("base_url") or ""),
        "api_key": str((data or {}).get("api_key") or ""),
        "model": str((data or {}).get("model") or ""),
        "ack_privacy": bool((data or {}).get("ack_privacy", False)),
    }
    smtp = (data or {}).get("smtp")
    if isinstance(smtp, dict):
        # 类型不强转：port 可为 int，use_tls 可为 bool，原样落盘
        payload["smtp"] = {k: smtp[k] for k in SMTP_FIELDS if k in smtp}
    plain = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    blob = _MAGIC + _protect(plain)

    path = secrets_path()
    folder = os.path.dirname(path)
    if folder:
        os.makedirs(folder, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".secrets-", suffix=".tmp", dir=folder or ".")
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(blob)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    except Exception:
        try:
            os.remove(tmp)
        except OSError:
            pass
        raise


def update_secrets(changes: dict) -> dict:
    """局部更新：只覆盖传进来的非 None 字段，返回更新后的完整内容。

    ``None`` 表示「这次不动这个字段」——CLI 只给 ``--model`` 时不该把
    已经存下的 key 抹掉。``smtp`` 是嵌套字典，按已知字段逐项合并，
    不会把没提的 SMTP 字段（以及 AI 凭据）一起抹掉。
    """
    data = load_secrets()
    for key, value in (changes or {}).items():
        if key == "smtp":
            if isinstance(value, dict):
                merged = dict(data.get("smtp") or {})
                for field, field_value in value.items():
                    if field in SMTP_FIELDS and field_value is not None:
                        merged[field] = field_value
                data["smtp"] = merged
            continue
        if key in SECRET_FIELDS and value is not None:
            data[key] = value
    save_secrets(data)
    return {k: data.get(k) for k in SECRET_FIELDS}


def clear_secrets() -> None:
    """删除加密存储。文件本来就不存在也算成功。"""
    try:
        os.remove(secrets_path())
    except FileNotFoundError:
        pass
