"""作品附件的本地存储。

用户选中的演示视频 / 展示截图**复制**到 ``%APPDATA%\\boss-helper\\attachments\\``，
配置里只记复制后的路径。

为什么不记原始路径：用户挪走文件、清理下载目录之后，下次发信会**静默少附件** ——
而「这封信少了演示视频」要等发出去之后才发现，没有补救机会。
复制一份的代价是几十 MB 磁盘，换的是「发出去了就一定是完整的」。
"""
from __future__ import annotations

import os
import shutil
from pathlib import Path

from src.email.limits import IMAGE_EXTS, IMAGE_MAX_BYTES, VIDEO_EXTS, VIDEO_MAX_BYTES

# 两个槽位语义不同：视频进附件，图内嵌正文。不能混成一个列表。
KIND_VIDEO = "video"
KIND_IMAGE = "image"
KINDS = (KIND_VIDEO, KIND_IMAGE)

# 配置里对应的键名
CFG_KEYS = {KIND_VIDEO: "demo_video", KIND_IMAGE: "showcase_image"}


class AttachmentError(ValueError):
    """附件不能收：类型不对、太大、读不到。"""


def attachments_dir() -> str:
    """用户级附件目录。跟 secrets.dat 同级，不污染项目目录。"""
    appdata = os.environ.get("APPDATA") or os.path.expanduser("~")
    return os.path.join(appdata, "boss-helper", "attachments")


def _ext(path: str) -> str:
    return os.path.splitext(str(path or ""))[1].lower()


def validate(kind: str, path: str) -> int:
    """校验类型与体积，返回字节数。不合法抛 AttachmentError。"""
    if kind not in KINDS:
        raise AttachmentError(f"未知的附件槽位: {kind}")
    if not str(path or "").strip():
        raise AttachmentError("文件路径为空")
    if not os.path.isfile(path):
        raise AttachmentError(f"文件不存在: {path}")

    ext = _ext(path)
    size = os.path.getsize(path)
    name = os.path.basename(path)

    if kind == KIND_VIDEO:
        if ext not in VIDEO_EXTS:
            raise AttachmentError(
                f"{name} 不是视频（支持 {', '.join(VIDEO_EXTS)}）")
        if size > VIDEO_MAX_BYTES:
            raise AttachmentError(
                f"{name} 有 {size / 1024 / 1024:.1f}MB，超过 "
                f"{VIDEO_MAX_BYTES // 1024 // 1024}MB 上限。"
                "更大的文件建议放到网盘或视频站，用链接代替附件")
    else:
        if ext not in IMAGE_EXTS:
            raise AttachmentError(
                f"{name} 不是图片（支持 {', '.join(IMAGE_EXTS)}）")
        if size > IMAGE_MAX_BYTES:
            raise AttachmentError(
                f"{name} 有 {size / 1024 / 1024:.1f}MB，超过 "
                f"{IMAGE_MAX_BYTES // 1024 // 1024}MB 上限")
    return size


def store(kind: str, source: str) -> dict:
    """校验并复制到附件目录，返回 ``{kind, path, name, size}``。

    同名文件直接覆盖 —— 用户重选同一个文件时，不该在目录里堆出
    ``demo.mp4``、``demo(1).mp4``、``demo(2).mp4``。
    """
    size = validate(kind, source)
    target_dir = attachments_dir()
    name = os.path.basename(source)
    target = os.path.join(target_dir, name)
    try:
        os.makedirs(target_dir, exist_ok=True)
        if os.path.abspath(source) != os.path.abspath(target):
            shutil.copy2(source, target)
    except OSError as exc:
        raise AttachmentError(f"复制到附件目录失败: {exc}") from exc
    return {"kind": kind, "path": target, "name": name, "size": size}


def remove(path: str) -> bool:
    """删掉附件目录里的文件。返回是否真的删了。

    只删附件目录里的东西 —— 传进来的路径若不在这个目录下，一律不动，
    避免「移除附件」变成删用户的原始文件。
    """
    text = str(path or "").strip()
    if not text:
        return False
    target_dir = os.path.abspath(attachments_dir())
    target = os.path.abspath(text)
    if not target.startswith(target_dir + os.sep):
        return False
    try:
        if os.path.isfile(target):
            os.remove(target)
            return True
    except OSError:
        return False
    return False


def describe(path: str) -> dict:
    """给界面用的描述。文件不在了要能看出来，别显示成「已配置」。"""
    text = str(path or "").strip()
    if not text:
        return {"path": "", "name": "", "size": 0, "exists": False}
    p = Path(text)
    try:
        size = p.stat().st_size if p.is_file() else 0
    except OSError:
        size = 0
    return {"path": text, "name": p.name, "size": size, "exists": p.is_file()}
