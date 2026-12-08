"""邮件草稿生成：只拼字符串，不联网、不读文件、不发送。

P3 的范围是「生成 + 预览」。真正的 SMTP 发送在 P4，本模块不引入任何发送库，
也不做任何网络或文件系统访问——附件只按扩展名做路径字符串检查。

模板默认值必须留在代码里（ADR-0007）：``prompts/`` 这类文件可能被删除或
gitignore，程序仍要能启动并生成一份可用的草稿。``cfg`` 只做覆盖，不做唯一来源。
"""

import os
import re

# ── 默认值（ADR-0007：默认值在代码里，cfg 只负责覆盖） ──────────────────

DEFAULT_SUBJECT_TEMPLATE = "应聘 {title} — {sender}"

DEFAULT_BODY_TEMPLATE = """您好：

在小红书上看到您发布的「{title}」相关招聘信息，很感兴趣。

{opening}

随信附上我的简历（{resume_name}），方便您快速了解我的背景。
{links}
期待有机会进一步沟通，谢谢！

{sender}"""

# 关键词表：故意的「笨扫描」，只按字面匹配。真正的个性化留给 personalize 钩子。
HIGHLIGHT_VOCAB = (
    "Python", "FastAPI", "Django", "Flask", "Agent", "RAG", "LLM",
    "大模型", "向量", "检索", "机器学习", "算法", "后端", "前端",
    "React", "Vue", "SQL", "Docker", "Kubernetes", "微服务", "分布式",
    "ETL", "NLP", "PyTorch", "TensorFlow", "LangChain", "数据",
)
HIGHLIGHT_LIMIT = 4
HIGHLIGHT_SENTENCE = "笔记里提到 {words}，这些方向我有对应经验。"
# 没命中任何关键词时只表达兴趣，不编造技能，避免把不存在的经验写进邮件。
NO_HIGHLIGHT_SENTENCE = "看到这个方向后我很感兴趣，希望进一步了解岗位的具体需求。"

# 视频附件一律不带：ADR-0009 决定演示走正文链接，视频附件会拉高垃圾邮件评分。
VIDEO_EXTS = (".mp4", ".mov", ".avi", ".mkv", ".webm", ".m4v")

_EMAIL_RE = re.compile(r"[^@\s]+@[^@\s]+\.[^@\s]+")
# 收件人为空时模板会留下悬空的分隔符（如「应聘 后端 — 」），统一在结尾清掉。
_TRAILING_SEP_RE = re.compile(r"[\s—\-|｜]+$")


def personalize(text: str) -> str:
    """正文个性化的默认钩子：原样返回。

    将来的 AI 个性化从这里接：``cfg["personalize"]`` 传入一个可调用对象即可
    替换，:func:`build_draft` 只在成稿后调用一次。
    """
    return text


def _first_text(source: dict, keys: tuple[str, ...]) -> str:
    """按顺序取第一个非空字符串字段。"""
    for key in keys:
        value = source.get(key)
        if value is None:
            continue
        text = str(value).strip()
        if text:
            return text
    return ""


def _link(value) -> str:
    return str(value).strip() if value else ""


def _basename(path: str) -> str:
    """只做字符串切分，不碰文件系统。"""
    name = str(path or "").replace("\\", "/").rstrip("/")
    return name.rsplit("/", 1)[-1]


def _pick_highlights(text: str) -> list[str]:
    """按词表做大小写不敏感扫描，返回按出现顺序的前 4 个词。"""
    lowered = (text or "").lower()
    hits: list[tuple[int, str]] = []
    for word in HIGHLIGHT_VOCAB:
        pos = lowered.find(word.lower())
        if pos >= 0:
            hits.append((pos, word))
    hits.sort(key=lambda item: item[0])

    picked: list[str] = []
    for _pos, word in hits:
        picked.append(word)
        if len(picked) >= HIGHLIGHT_LIMIT:
            break
    return picked


def _highlight_block(text: str) -> str:
    picked = _pick_highlights(text)
    if not picked:
        return NO_HIGHLIGHT_SENTENCE
    return HIGHLIGHT_SENTENCE.format(words="、".join(picked))


def _links_block(github: str, video: str) -> str:
    """把链接预拼成一块。视频为空时整句不生成，正文里不会出现「视频」字样。"""
    lines: list[str] = []
    if github:
        lines.append(f"GitHub：{github}")
    if video:
        lines.append(f"作品演示（视频）：{video}")
    return "\n".join(lines)


# 笔记标题常带 emoji 和感叹号，直接塞进邮件主题很不专业
_TITLE_NOISE_RE = re.compile(r"[🌀-🫿☀-➿️]+")
_TITLE_TAIL_RE = re.compile(r"[!！~～\s]+$")


def _clean_title(text: str, limit: int = 40) -> str:
    """笔记标题 → 能当邮件主题用的岗位名。

    去掉 emoji、折叠空白、切掉结尾感叹号，超长截断。
    """
    clean = _TITLE_NOISE_RE.sub("", text or "")
    # 感叹号在邮件主题里显得像广告，一律去掉（不只结尾）
    clean = re.sub(r"[!！]+", "", clean)
    clean = re.sub(r"\s+", " ", clean).strip()
    clean = _TITLE_TAIL_RE.sub("", clean)
    return clean[:limit].strip()


def _collapse_blank(text: str) -> str:
    """连续 3 个以上换行压成 2 个 —— 可选段落为空时不留空洞。"""
    return re.sub(r"\n{3,}", "\n\n", text)


def _normalize_subject(text: str) -> str:
    """折叠空白并清掉结尾的悬空分隔符（sender 为空时的遗留）。"""
    collapsed = re.sub(r"\s+", " ", text or "").strip()
    return _TRAILING_SEP_RE.sub("", collapsed)


def _collect_attachments(note: dict, resume_path: str) -> tuple[list[str], list[str]]:
    """返回 (保留的 PDF 附件, 警告列表)，只检查扩展名，不 stat 文件。

    约束：最多 1 个简历 PDF；视频附件带 spam 风险（ADR-0009 约定走链接）；
    其它非 PDF 一律忽略并留下警告。
    """
    extra = note.get("attachments")
    if not isinstance(extra, list):
        extra = []
    candidates = [resume_path] + extra

    kept: list[str] = []
    warnings: list[str] = []
    for raw in candidates:
        if not isinstance(raw, str) or not raw.strip():
            continue
        path = raw.strip()
        ext = os.path.splitext(path)[1].lower()
        if ext in VIDEO_EXTS:
            warnings.append(
                f"附件 {_basename(path)} 是视频，已忽略：视频附件会拉高垃圾邮件评分，"
                "演示内容请走正文链接（ADR-0009）。"
            )
            continue
        if ext != ".pdf":
            warnings.append(f"附件 {_basename(path)} 不是 PDF，已忽略。")
            continue
        if kept:
            warnings.append(f"只保留一个简历 PDF，已忽略多余的 {_basename(path)}。")
            continue
        kept.append(path)
    return kept, warnings


def _render(template: str, mapping: dict[str, str]) -> str:
    """渲染模板；任何格式化异常都翻译成人话，不把 traceback 漏给前端。"""
    try:
        return template.format(**mapping)
    except Exception as exc:  # noqa: BLE001 - 模板来自 cfg，异常类型不可枚举
        raise ValueError(f"模板渲染失败: {exc}") from exc


def build_draft(note: dict, resume_path: str, cfg: dict) -> dict:
    """生成一份邮件草稿，返回数据契约里的 dict；校验失败也不抛异常。

    只做字符串处理：不 stat、不读文件、不发网络请求。附件只按扩展名筛选。
    校验顺序：收件邮箱 → 可用 PDF → 模板渲染 → 正文非空。
    """
    note = note if isinstance(note, dict) else {}
    cfg = cfg if isinstance(cfg, dict) else {}

    to = _first_text(note, ("to", "email"))
    if not to:
        return {"ok": False, "error": "收件邮箱为空，无法生成邮件草稿"}
    if not _EMAIL_RE.fullmatch(to):
        return {"ok": False, "error": f"收件邮箱格式不正确：{to}"}

    title = _first_text(note, ("title",))
    company = _first_text(note, ("company",))
    note_id = _first_text(note, ("note_id", "job_id", "encrypt_job_id", "id"))
    text = _first_text(note, ("text", "jd", "body", "desc"))
    sender = _first_text(cfg, ("sender_name",))

    attachments, warnings = _collect_attachments(note, resume_path)
    if not attachments:
        return {
            "ok": False,
            "error": "缺少可用的 PDF 简历附件：请提供 resume_path 或 note.attachments 里的 .pdf",
        }

    links = note.get("links")
    links = links if isinstance(links, dict) else {}
    github = _link(links.get("github")) or _link(cfg.get("github"))
    video = _link(links.get("video"))

    subject_template = str(cfg.get("subject_template") or DEFAULT_SUBJECT_TEMPLATE)
    body_template = str(cfg.get("body_template") or DEFAULT_BODY_TEMPLATE)

    # AI 写的开场段（来自评分阶段）优先；没有才退回关键词摘要那条笨扫描
    opening = _first_text(note, ("opening", "greeting")) or _highlight_block(text)

    mapping = {
        "title": _clean_title(title),
        "company": company,
        "sender": sender,
        "to": to,
        "note_id": note_id,
        "resume_name": _basename(attachments[0]),
        "opening": opening,
        "highlights": _highlight_block(text),
        "links": _links_block(github, video),
    }

    try:
        subject = _normalize_subject(_render(subject_template, mapping))
        body = _render(body_template, mapping)
    except ValueError as exc:
        return {"ok": False, "error": str(exc)}

    if not body.strip():
        return {"ok": False, "error": "邮件正文为空，请检查 body_template"}

    personalizer = cfg.get("personalize")
    if not callable(personalizer):
        personalizer = personalize
    body = personalizer(body)
    if not isinstance(body, str):
        body = str(body)
    if not body.strip():
        return {"ok": False, "error": "邮件正文为空，请检查 personalize 钩子"}
    body = _collapse_blank(body)

    meta_in = note.get("meta")
    meta = dict(meta_in) if isinstance(meta_in, dict) else {}
    meta.setdefault("base", "")
    meta.setdefault("source", "xhs")

    return {
        "ok": True,
        "note_id": note_id,
        "to": to,
        "company": company,
        "title": title,
        "subject": subject,
        "body": body,
        "attachments": attachments,
        "links": {"github": github, "video": video},
        "meta": meta,
        "warnings": warnings,
    }
