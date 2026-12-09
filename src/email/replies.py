"""HR 回复记录。

邮件发出去之后，人的动作是「等回复 → 判断下一步」。这套东西要能回答两个问题：
这封回了吗？回的是什么？

存储分两处，各有各的职责：

- ``tracking.json``：按岗位存的**当前状态**（已投 / 已回复），复核页直接读它渲染角标。
  回复只留最后一次，因为它回答的是「现在什么情况」。
- ``email_replies.jsonl``：只追加的**事件流**。同一个 HR 可能先自动回复、再约面试，
  历史不能被覆盖。排查「我到底跟谁聊到哪一步」靠它。

按收件邮箱反查岗位：一个邮箱可能对应多篇笔记（同域去重时只发了一封），
所以取「这个邮箱命中的第一篇」并把命中的岗位 id 全记下来。
"""
from __future__ import annotations

import glob
import json
import os
from datetime import datetime

from src.tracking import Tracker, track_key

# 只认这几种：不认识的种类会让复核页显示成空白角标，不如直接拒
REPLY_KINDS = {
    "interview": "面试邀约",
    "reject": "已拒绝",
    "info": "补充信息",
    "auto": "自动回复",
}


class ReplyError(ValueError):
    """回复记录写不进去。"""


def _output_dir(platform: str) -> str:
    from src.config import get_config

    return get_config("chrome", platform=platform or None)["output_dir"]


def _latest_jobs_file(platform: str) -> str:
    files = sorted(glob.glob(os.path.join(_output_dir(platform), "jobs_*.json")))
    return files[-1] if files else ""


def find_jobs_by_email(email: str, platform: str) -> tuple[list[dict], str]:
    """按收件邮箱找回岗位。返回 (命中的岗位列表, 数据文件路径)。

    邮箱大小写不敏感 —— HR 写 Hr@X.com 和 hr@x.com 是同一个收件人。
    """
    target = str(email or "").strip().lower()
    if not target:
        return [], ""
    path = _latest_jobs_file(platform)
    if not path:
        return [], ""
    try:
        with open(path, "r", encoding="utf-8") as f:
            jobs = json.load(f)
    except (OSError, json.JSONDecodeError):
        return [], path
    hits = [j for j in jobs if isinstance(j, dict)
            and str((j.get("contacts") or {}).get("email") or "").strip().lower() == target]
    return hits, path


def record_reply(to: str, kind: str, note: str = "", platform: str = "xhs") -> dict:
    """记一条 HR 回复。

    岗位状态置为 ``applied``（已经投过了，回复不代表状态倒退），
    回复本身写进 ``reply_kind`` / ``reply_note`` / ``replied_at`` 三个字段。
    """
    if kind not in REPLY_KINDS:
        raise ReplyError(f"不认识的回复类型: {kind}（可选: {', '.join(REPLY_KINDS)}）")
    address = str(to or "").strip()
    if not address:
        raise ReplyError("收件邮箱不能为空")

    hits, path = find_jobs_by_email(address, platform)
    if not hits:
        raise ReplyError(f"没有哪个岗位的收件人是 {address}（数据文件: {path or '无'}）")

    out_dir = _output_dir(platform)
    tracker = Tracker(path=os.path.join(out_dir, "tracking.json"))
    now = datetime.now().isoformat(timespec="seconds")
    label = REPLY_KINDS[kind]

    keys: list[str] = []
    for job in hits:
        key = track_key(str(job.get("security_id") or ""),
                        str(job.get("encrypt_job_id") or ""))
        if not key:
            continue
        keys.append(key)
        record = dict(tracker.get(key) or {})
        record.update({
            "status": "applied",
            # 人自己写的备注不能被机器覆盖；只有空的才填一句摘要
            "note": record.get("note") or f"{label}（{now[:10]}）",
            "reply_kind": kind,
            "reply_label": label,
            "reply_note": str(note or "").strip(),
            "replied_at": now,
            "updated_at": now,
        })
        tracker.update(key, record)

    event = {"at": now, "to": address, "kind": kind, "label": label,
             "note": str(note or "").strip(), "job_keys": keys, "source_file": path}
    with open(os.path.join(out_dir, "email_replies.jsonl"), "a", encoding="utf-8") as f:
        f.write(json.dumps(event, ensure_ascii=False) + "\n")

    return {"ok": True, "to": address, "kind": kind, "label": label,
            "jobs": len(keys), "file": path}
