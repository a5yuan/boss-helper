"""一键自动更新：检测 GitHub Release、下载、SHA256 校验、生成换包脚本。

分发形态见 ADR-0014：onedir 的 zip 发到 GitHub Releases，应用自己下载、
校验、换包装重启。本模块只做纯逻辑，HTTP 客户端可注入（``http_get``），
单测不打真网；进程退出和起 updater 由调用方（``server/app.py``）负责。

为什么不能自己换文件：onedir 的 exe 与 ``_internal/`` 正在被当前进程占用，
Windows 不允许覆盖已加载的可执行文件。所以 :func:`apply_update` 只解压到
临时目录并生成一个 ``.bat``，由它等主进程退出后再 ``robocopy`` 换包。
"""
from __future__ import annotations

import hashlib
import hmac
import os
import re
import tempfile
import uuid
import zipfile

DEFAULT_REPO = "a5yuan/boss-helper"
RELEASES_API = "https://api.github.com/repos/{repo}/releases/latest"
API_TIMEOUT = 5
DOWNLOAD_TIMEOUT = 120
CHUNK_SIZE = 256 * 1024

_VERSION_RE = re.compile(r"^[vV]?(\d+(?:\.\d+)*)$")
_SHA_RE = re.compile(r"[0-9a-fA-F]{64}")


class UpdateError(RuntimeError):
    """更新流程不能再继续（哈希不匹配、包结构不对、写盘失败等）。"""


def _trace(fn: str, msg: str, data: dict | None = None, scope: str = "update") -> None:
    """写 tracer；延迟 import，保持本模块是纯逻辑叶子。"""
    try:
        from server.tracer import tracer

        tracer.internal(f"update.py:{fn}", msg, data or {}, scope=scope)
    except Exception:  # noqa: BLE001 - 追踪不可用不能影响更新判断
        pass


def _parse_version(text: str) -> tuple[int, ...] | None:
    """``v0.2.2`` / ``0.2`` → 数字元组；不是纯数字版本返回 None。"""
    match = _VERSION_RE.match(str(text or "").strip())
    if not match:
        return None
    return tuple(int(part) for part in match.group(1).split("."))


def _is_newer(latest: str, current: str) -> bool:
    """按数字段比较；0.2 and 0.2.0 视为相同。"""
    a = _parse_version(latest)
    b = _parse_version(current)
    if a is None or b is None:
        return False
    width = max(len(a), len(b))
    return a + (0,) * (width - len(a)) > b + (0,) * (width - len(b))


def _normalize_sha(value) -> str:
    """取一个合法的 64 位十六进制 sha256；非法返回空串。"""
    text = str(value or "").strip().lower()
    if text.startswith("sha256:"):
        text = text[len("sha256:"):].strip()
    if not _SHA_RE.fullmatch(text):
        return ""
    return text


def _default_http_get(url: str, timeout: float = API_TIMEOUT,
                      stream: bool = False):
    """默认 HTTP 客户端。GitHub API 强制要求 User-Agent。"""
    import requests

    return requests.get(
        url,
        timeout=timeout,
        stream=stream,
        headers={
            "Accept": "application/vnd.github+json",
            "User-Agent": "boss-helper-updater",
            "X-GitHub-Api-Version": "2022-11-28",
        },
    )


def _pick_zip_asset(assets: list[dict]) -> dict | None:
    zips = [a for a in assets
            if str(a.get("name") or "").lower().endswith(".zip")]
    return zips[0] if zips else None


def _pick_sha_asset(assets: list[dict]) -> dict | None:
    """优先精确的 ``sha256.txt``，其次 ``*.sha256.txt`` / ``sha256*``。"""
    names = [(a, str(a.get("name") or "").lower()) for a in assets]
    for asset, name in names:
        if name == "sha256.txt":
            return asset
    for asset, name in names:
        if name.endswith(".sha256.txt") or name.startswith("sha256"):
            return asset
    return None


def _fetch_sha256(asset: dict, get, timeout: float) -> str:
    """下载 ``sha256.txt`` 并取出哈希；取不到返回空串。

    文件里既可以是裸哈希（sha256sum 的输出带两空格和文件名），也兼容
    ``SHA256: <hash>`` 的写法——直接全文搜 64 位十六进制，比按行切更稳。
    """
    url = str(asset.get("browser_download_url") or "")
    if not url:
        return ""
    try:
        resp = get(url, timeout=timeout)
    except Exception as exc:  # noqa: BLE001 - 由 check_latest 汇总成 error
        _trace("_fetch_sha256", "sha256.txt 下载失败", {"error": str(exc)})
        return ""
    if getattr(resp, "status_code", 0) != 200:
        return ""
    try:
        text = resp.text if isinstance(resp.text, str) else ""
    except Exception:  # noqa: BLE001
        return ""
    match = _SHA_RE.search(text)
    return match.group(0).lower() if match else ""


def check_latest(repo: str = DEFAULT_REPO, current_version: str = "",
                 *, http_get=None, timeout: float = API_TIMEOUT) -> dict:
    """查 GitHub Releases 最新版本。

    返回的 ``ok`` 表示「这次检查本身是否完成」，``has_update`` 才是结果。
    网络失败 / 没有 release / 解析失败一律返回 ``has_update=False`` +
    ``error``，**不抛异常**——启动时的一次检查不该把界面弄崩。
    """
    get = http_get or _default_http_get
    result = {
        "ok": False,
        "has_update": False,
        "current_version": str(current_version or ""),
        "latest_version": "",
        "download_url": "",
        "sha256": "",
        "notes": "",
        "error": "",
    }

    url = RELEASES_API.format(repo=repo)
    try:
        resp = get(url, timeout=timeout)
    except Exception as exc:  # noqa: BLE001 - 网络客户端可注入，失败原因必须回传
        result["error"] = f"检查更新失败（网络）：{exc}"
        _trace("check_latest", "GitHub API 请求失败", {"error": str(exc), "repo": repo})
        return result

    status = getattr(resp, "status_code", 0)
    if status == 404:
        result["error"] = "还没有发布过版本"
        return result
    if status != 200:
        result["error"] = f"GitHub API 返回 HTTP {status}"
        return result

    try:
        data = resp.json()
    except Exception as exc:  # noqa: BLE001
        result["error"] = f"Release 数据解析失败：{exc}"
        _trace("check_latest", "Release JSON 解析失败", {"error": str(exc)})
        return result
    if not isinstance(data, dict):
        result["error"] = "Release 数据格式不对"
        return result

    tag = str(data.get("tag_name") or "").strip()
    latest = tag[1:] if tag[:1] in ("v", "V") else tag
    if _parse_version(latest) is None:
        result["error"] = f"Release tag 不是可识别的版本号：{tag or '（空）'}"
        return result
    if _parse_version(current_version) is None:
        result["error"] = f"当前版本号不是可识别的版本号：{current_version or '（空）'}"
        return result

    result["ok"] = True
    result["latest_version"] = latest
    result["notes"] = str(data.get("body") or "")[:4000]

    if not _is_newer(latest, current_version):
        return result

    result["has_update"] = True
    assets = [a for a in (data.get("assets") or []) if isinstance(a, dict)]
    zip_asset = _pick_zip_asset(assets)
    if zip_asset is None:
        result["has_update"] = False
        result["error"] = "最新 Release 里没有 zip 包"
        return result
    result["download_url"] = str(zip_asset.get("browser_download_url") or "")

    # 发布侧首选 assets 里的 sha256.txt（见 docs/release.md，方案 a）；
    # 没有时退回 GitHub 给 asset 算的 digest 字段，少一次请求也更难写错。
    sha_asset = _pick_sha_asset(assets)
    sha = _fetch_sha256(sha_asset, get, timeout) if sha_asset else ""
    if not sha:
        sha = _normalize_sha(zip_asset.get("digest"))
    result["sha256"] = sha
    if not sha:
        result["error"] = "发布缺少 sha256.txt，无法校验，已禁用自动更新"
    return result


def _sha256_file(path: str) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def verify_sha256(file_path: str, expected: str) -> str:
    """算文件哈希并比对；不匹配或期望值非法都抛 :class:`UpdateError`。"""
    want = _normalize_sha(expected)
    if not want:
        raise UpdateError("缺少合法的 SHA256，拒绝校验")
    actual = _sha256_file(file_path)
    if not hmac.compare_digest(actual, want):
        raise UpdateError(f"SHA256 不匹配：期望 {want}，实际 {actual}")
    return actual


def download(url: str, dest: str, expected_sha256: str, *, http_get=None,
             timeout: float = DOWNLOAD_TIMEOUT, progress=None) -> str:
    """下载到 ``dest``，先写 ``dest.part``，校验通过才原子改名。

    失败（含哈希不匹配、网络中断）一律删掉临时文件再抛
    :class:`UpdateError`；``progress(done, total)`` 用于前端显示进度，
    ``total`` 取不到时是 0。
    """
    if not _normalize_sha(expected_sha256):
        raise UpdateError("缺少合法的 SHA256，拒绝下载")
    get = http_get or _default_http_get
    parent = os.path.dirname(os.path.abspath(dest))
    os.makedirs(parent, exist_ok=True)
    part = dest + ".part"

    try:
        resp = get(url, timeout=timeout, stream=True)
        status = getattr(resp, "status_code", 0)
        if status != 200:
            raise UpdateError(f"下载失败：HTTP {status}")
        headers = getattr(resp, "headers", None) or {}
        try:
            total = int(headers.get("Content-Length") or 0)
        except (TypeError, ValueError):
            total = 0
        done = 0
        with open(part, "wb") as handle:
            for chunk in resp.iter_content(CHUNK_SIZE):
                if not chunk:
                    continue
                handle.write(chunk)
                done += len(chunk)
                if progress:
                    progress(done, total)
        digest = verify_sha256(part, expected_sha256)
        os.replace(part, dest)
        return digest
    except UpdateError:
        raise
    except Exception as exc:  # noqa: BLE001 - 网络/写盘边界，统一转成 UpdateError
        raise UpdateError(f"下载失败：{exc}") from exc
    finally:
        # 成功后 part 已被 os.replace 吃掉；失败时把半截文件清掉。
        try:
            if os.path.exists(part):
                os.remove(part)
        except OSError:
            _trace("download", "临时文件清理失败", {"path": part})


def _safe_extract(zip_path: str, dest: str) -> None:
    """解压前检查每个成员都落在目标目录内（防 zip slip）。"""
    root = os.path.abspath(dest)
    try:
        with zipfile.ZipFile(zip_path) as zf:
            for member in zf.infolist():
                target = os.path.abspath(os.path.join(root, member.filename))
                try:
                    inside = os.path.commonpath([root, target]) == root
                except ValueError:
                    inside = False
                if not inside:
                    raise UpdateError(f"更新包含有非法路径：{member.filename}")
            zf.extractall(root)
    except UpdateError:
        raise
    except (zipfile.BadZipFile, OSError) as exc:
        raise UpdateError(f"解压更新包失败：{exc}") from exc


def _locate_package(staging: str, exe_name: str | None) -> tuple[str, str]:
    """在解压目录里找 onedir 包根：唯一的 .exe + ``_internal/``。

    zip 可能带一层目录（通常如此），也可能直接把内容摊在根上，两种都认。
    """
    candidates = [staging]
    try:
        for name in sorted(os.listdir(staging)):
            path = os.path.join(staging, name)
            if os.path.isdir(path):
                candidates.append(path)
    except OSError as exc:
        raise UpdateError(f"读取解压目录失败：{exc}") from exc

    for root in candidates:
        try:
            entries = os.listdir(root)
        except OSError:
            continue
        exes = [n for n in entries
                if n.lower().endswith(".exe")
                and os.path.isfile(os.path.join(root, n))]
        if exe_name:
            exes = [n for n in exes if n.lower() == exe_name.lower()]
        if len(exes) == 1 and os.path.isdir(os.path.join(root, "_internal")):
            return root, exes[0]
    raise UpdateError("更新包里找不到唯一的 .exe + _internal，拒绝替换")


def _bat_escape(path: str) -> str:
    """双引号内的路径只要防 ``%`` 被当成环境变量即可。"""
    return str(path).replace("%", "%%")


def _updater_batch(package_root: str, install_dir: str, exe_name: str,
                   process_id: int | None, staging: str) -> str:
    """生成换包批处理。

    顺序：等主进程退出（按 PID，拿不到 PID 时按镜像名）→ robocopy /MIR
    替换整个目录 → 重启新 exe；失败也把旧 exe 拉起来，避免用户双击没反应。
    robocopy 输出写到 ``%TEMP%\\boss-helper-update.log`` 供排查。
    """
    src = _bat_escape(os.path.abspath(package_root))
    dst = _bat_escape(os.path.abspath(install_dir))
    stage = _bat_escape(os.path.abspath(staging))
    exe = _bat_escape(exe_name)

    if process_id:
        wait = (
            ':wait\n'
            'tasklist /FI "PID eq %PID%" /NH 2>nul | findstr /C:"%PID%" >nul\n'
            'if not errorlevel 1 (\n'
            '  timeout /t 1 /nobreak >nul\n'
            '  goto wait\n'
            ')\n'
        )
        pid_line = f'set "PID={int(process_id)}"\n'
    else:
        wait = (
            ':wait\n'
            'tasklist /FI "IMAGENAME eq %EXE%" /NH 2>nul | findstr /I /C:"%EXE%" >nul\n'
            'if not errorlevel 1 (\n'
            '  timeout /t 1 /nobreak >nul\n'
            '  goto wait\n'
            ')\n'
        )
        pid_line = ""

    return (
        '@echo off\n'
        'rem 由 boss-helper 自动更新生成；主进程退出后才替换文件。\n'
        'chcp 65001 >nul\n'
        'setlocal\n'
        f'set "SRC={src}"\n'
        f'set "DST={dst}"\n'
        f'set "STAGE={stage}"\n'
        f'set "EXE={exe}"\n'
        f'{pid_line}'
        'set "LOG=%TEMP%\\boss-helper-update.log"\n'
        f'{wait}'
        'robocopy "%SRC%" "%DST%" /MIR /R:3 /W:1 /NFL /NDL /NJH /NJS /NP >> "%LOG%" 2>&1\n'
        'if errorlevel 8 goto fail\n'
        'start "" /D "%DST%" "%DST%\\%EXE%"\n'
        'goto cleanup\n'
        ':fail\n'
        'echo robocopy 失败，已回退到旧版本 >> "%LOG%"\n'
        'start "" /D "%DST%" "%DST%\\%EXE%"\n'
        ':cleanup\n'
        'rmdir /s /q "%STAGE%" >nul 2>&1\n'
        '(goto) 2>nul & del "%~f0"\n'
    )


def apply_update(zip_path: str, install_dir: str, *, exe_name: str | None = None,
                 process_id: int | None = None, updater_path: str | None = None,
                 work_dir: str | None = None) -> str:
    """解压并校验包结构，生成 updater 脚本，返回脚本路径。

    这里**不动** ``install_dir``：当前 exe 还被本进程占用，只能交给
    updater 在主进程退出后做。解压目录默认放系统临时目录，换包后由脚本删除。
    """
    if not os.path.isfile(zip_path):
        raise UpdateError(f"更新包不存在：{zip_path}")
    install_dir = os.path.abspath(install_dir)
    if not os.path.isdir(install_dir):
        raise UpdateError(f"安装目录不存在：{install_dir}")

    staging = tempfile.mkdtemp(prefix=f"boss-helper-update-{uuid.uuid4().hex[:8]}-",
                               dir=work_dir or None)
    try:
        _safe_extract(zip_path, staging)
        package_root, found_exe = _locate_package(staging, exe_name)
        script = updater_path or os.path.join(
            tempfile.gettempdir(), f"boss-helper-updater-{uuid.uuid4().hex[:8]}.bat")
        batch = _updater_batch(package_root, install_dir, found_exe,
                               process_id, staging)
        # 固定 UTF-8 + 脚本首行 chcp 65001：中文路径在任意区域设置下都不乱码。
        with open(script, "w", encoding="utf-8", newline="\r\n") as handle:
            handle.write(batch)
        return script
    except Exception:
        # 脚本还没生成/还没启动，临时目录没人会删，必须自己清。
        _remove_tree(staging)
        raise


def _remove_tree(path: str) -> None:
    import shutil

    try:
        shutil.rmtree(path, ignore_errors=True)
    except Exception:  # noqa: BLE001 - 清理失败不影响主流程
        pass
