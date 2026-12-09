"""附件类型与体积上限的唯一来源。

单独一个模块，是因为 compose（生成草稿）和 attachments（上传校验）
都要用，而 attachments 又要 import compose 的常量 —— 放一起会循环引用。
sender 从 compose 转出，历史调用点不用改。
"""
from __future__ import annotations

VIDEO_EXTS = (".mp4", ".mov", ".avi", ".mkv", ".webm", ".m4v")
IMAGE_EXTS = (".png", ".jpg", ".jpeg", ".gif")

# 25MB 是 Gmail 的收件线，最保守。超过这个量级的东西属于「文件传输」，
# 应该走链接而不是附件 —— 而且大附件会把陌生邮件直接打进垃圾箱。
VIDEO_MAX_BYTES = 25 * 1024 * 1024

# 展示图内嵌在正文里，太大既拖慢发送也没有意义
IMAGE_MAX_BYTES = 5 * 1024 * 1024
