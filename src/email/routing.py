"""岗位 → 邮件草稿的路由：挑简历、换 PDF、拼字段。

复核页拿到的是一条采集岗位，不是人工整理好的 note。本模块负责把岗位字段
翻译成 :func:`src.email.compose.build_draft` 认识的 note，并按关键词挑一份
简历，把它的路径换成可发送的 PDF。

**没有 PDF 就返回空串，绝不拿 .md 顶替**：发送端只接受 PDF，拿 .md 当附件
只会在发送那一刻被拒（``attachment_not_pdf``），错误离用户更远；在草稿阶段
就明确「这封信不能发」，用户才知道该去补 PDF。
"""

import os

from src.ai.resume import ResumeError, ResumeLibrary
from src.email.compose import build_draft

_NO_PDF_WARNING = "没有找到可用的简历 PDF（简历只接受 .pdf），这封信不能发送。"


def _text(value) -> str:
    """取字符串并去空白；None 当空串。"""
    return str(value).strip() if value is not None else ""


def _as_list(value) -> list:
    return list(value) if isinstance(value, list) else []


# 能换出同名 PDF 的文本简历后缀。上传 PDF 会自动生成 .txt 与 .pdf 一对。
TEXT_RESUME_EXTS = (".md", ".markdown", ".txt")


def pdf_for_entry(entry: dict) -> str:
    """简历条目对应的 PDF 路径；找不到返回空串。

    - ``.pdf`` 且文件存在 → 原路径
    - 文本类（``.md`` / ``.markdown`` / ``.txt``）→ 同名 ``.pdf`` 且文件存在 → 该路径
    - 其它扩展名 / 文件不存在 → 空串（不回落到文本文件）

    ``.txt`` 是「上传 PDF 自动抽文本」产生的（``src/ai/resume_store.py``）：
    两个文件同名不同后缀放在同一目录，所以这里按后缀换一下就能找到附件。
    """
    entry = entry if isinstance(entry, dict) else {}
    path = _text(entry.get("path"))
    if not path:
        return ""
    ext = os.path.splitext(path)[1].lower()
    if ext == ".pdf":
        candidate = path
    elif ext in TEXT_RESUME_EXTS:
        candidate = os.path.splitext(path)[0] + ".pdf"
    else:
        return ""
    return candidate if os.path.isfile(candidate) else ""


def note_from_job(job: dict) -> dict:
    """把采集岗位翻译成 build_draft 的 note；字段缺失一律空串。

    公司名优先 ``company``，没有就用小红书笔记的 ``author``——小红书招聘帖
    经常没有公司字段，署名用作者比留空更像一封正常的信。
    """
    job = job if isinstance(job, dict) else {}
    contacts = job.get("contacts")
    contacts = contacts if isinstance(contacts, dict) else {}
    return {
        "to": _text(contacts.get("email")),
        "title": _text(job.get("title")),
        "text": _text(job.get("jd")),
        "company": _text(job.get("company")) or _text(job.get("author")),
        "job_id": _text(job.get("encrypt_job_id")),
        "meta": {"base": _text(job.get("base"))},
    }


def _resume_entries(ai_cfg: dict) -> list[dict]:
    """只留同时有 path 和 label 的简历条目。"""
    raw = ai_cfg.get("resumes")
    if not isinstance(raw, list):
        return []
    entries = []
    for item in raw:
        if not isinstance(item, dict):
            continue
        if not _text(item.get("path")) or not _text(item.get("label")):
            continue
        entries.append(item)
    return entries


def _pick_entry(job: dict, entries: list, default_label) -> dict | None:
    """按关键词挑简历条目；没有可用条目返回 None。"""
    if not entries:
        return None
    try:
        library = ResumeLibrary(entries, default_label)
        return library.pick_entry(job)
    except ResumeError:
        return None


def _pdf_from_resume_path(resume_path) -> str:
    """把 ``ai.resume_path`` 按同样的 .md→.pdf 规则换成可发送的 PDF。"""
    path = _text(resume_path)
    if not path:
        return ""
    return pdf_for_entry({"path": path})


def _resolve_pdf(entry: dict | None, entries: list, ai_cfg: dict) -> str:
    """PDF 兜底顺序：选中的简历 → 默认简历 → ai.resume_path。"""
    pdf = pdf_for_entry(entry) if entry else ""
    if pdf:
        return pdf
    default_label = _text(ai_cfg.get("default_resume"))
    if default_label and (not entry or _text(entry.get("label")) != default_label):
        fallback = next(
            (e for e in entries if _text(e.get("label")) == default_label), None,
        )
        if fallback is not None:
            pdf = pdf_for_entry(fallback)
            if pdf:
                return pdf
    return _pdf_from_resume_path(ai_cfg.get("resume_path"))


def draft_for_job(job: dict, ai_cfg: dict, email_cfg: dict,
                  opening: str = "") -> dict:
    """为一条岗位生成邮件草稿；任何输入都不抛异常。

    返回的 dict 一定带 ``ok``、``warnings``（list）、``attachments``（list）、
    ``resume_label``（选中简历标签或空串）、``pdf``（实际附件路径或空串）。
    没有 PDF 时强制 ``ok`` 为假并清空附件，不伪造路径。

    ``opening`` 是评分阶段由 AI 写的开场段，传了就用作正文第一段；
    不传则退回关键词摘要（模板味重，只适合兜底）。
    """
    job = job if isinstance(job, dict) else {}
    ai_cfg = ai_cfg if isinstance(ai_cfg, dict) else {}
    email_cfg = email_cfg if isinstance(email_cfg, dict) else {}

    note = note_from_job(job)
    if opening:
        note["opening"] = opening
    entries = _resume_entries(ai_cfg)
    entry = _pick_entry(job, entries, ai_cfg.get("default_resume"))
    pdf = _resolve_pdf(entry, entries, ai_cfg)

    project_dir = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

    def _resolve(value) -> str:
        """配置里的相对路径按项目根解析，避免受运行目录影响。"""
        text = str(value or "").strip()
        if not text:
            return ""
        return text if os.path.isabs(text) else os.path.join(project_dir, text)

    cfg = {
        "sender_name": email_cfg.get("sender_name") or "",
        "github": email_cfg.get("github") or "",
        # 固定的展示图与演示视频：所有邮件通用，配置一次
        "showcase_image": _resolve(email_cfg.get("showcase_image")),
        "demo_video": _resolve(email_cfg.get("demo_video")),
    }
    draft = build_draft(note, pdf, cfg)
    if not pdf:
        # 附件为空时 build_draft 已经返回失败；这里统一补上「为什么」和警告
        draft["ok"] = False
        draft["attachments"] = []
        draft.setdefault("error", _NO_PDF_WARNING)
        warnings = _as_list(draft.get("warnings"))
        warnings.append(_NO_PDF_WARNING)
        draft["warnings"] = warnings

    draft["warnings"] = _as_list(draft.get("warnings"))
    draft["attachments"] = _as_list(draft.get("attachments"))
    draft["resume_label"] = _text(entry.get("label")) if isinstance(entry, dict) else ""
    draft["pdf"] = pdf
    return draft
