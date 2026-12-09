"""简历文件存储：收一份 PDF，同时产出附件用的 PDF 与 AI 用的纯文本。

同一份简历被两条路用，格式要求不同：

- 邮件附件必须是 **PDF**（``sender`` 只允许 PDF）
- AI 评分 / 生成开场段要 **纯文本**（``load_resume`` 读文本）

``ai.resumes[].path`` 约定写文本文件，``pdf_for_entry`` 自动换同名 ``.pdf`` 取附件 ——
所以把两个文件放同一个目录、同名不同后缀，现有逻辑一行都不用改。
"""
from __future__ import annotations

import os
import re
import shutil

from src.ai.resume import MAX_RESUME_CHARS

# 少于这个字数就认定「没抽到可用文本」（扫描件 / 图片型 PDF），让用户手填
MIN_USABLE_CHARS = 200


class ResumeStoreError(ValueError):
    """简历收不进来：类型不对、读不了、抽不出文本。"""


def resumes_dir() -> str:
    """用户级简历目录，跟 secrets / attachments 同级，不污染项目目录。"""
    appdata = os.environ.get("APPDATA") or os.path.expanduser("~")
    return os.path.join(appdata, "boss-helper", "resumes")


# PDF 里中文字之间常被插进空格（「张 三」），是字符逐个定位留的痕。
# 只清「两个 CJK 字符中间的那一个空格」，英文单词之间的空格不能动。
_CJK = r"\u4e00-\u9fff\u3400-\u4dbf"
_CJK_GAP = re.compile(rf"(?<=[{_CJK}])[ \t]+(?=[{_CJK}])")


def normalize_text(raw: str) -> str:
    """把 PDF 抽出来的文本收拾干净：清中文之间的空格、压掉多余空行。"""
    text = str(raw or "").replace("\r\n", "\n").replace("\r", "\n")
    text = _CJK_GAP.sub("", text)
    text = re.sub(r"[ \t]+\n", "\n", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def extract_text(pdf_path: str) -> str:
    """抽 PDF 的文字层。扫描件会返回空串 —— 那是调用方要处理的正常情况。"""
    try:
        from pypdf import PdfReader
    except ImportError as exc:  # 依赖没装
        raise ResumeStoreError(
            "缺少 pypdf，无法从 PDF 提取文字。请先 pip install -r requirements.txt，"
            "或者直接把简历内容粘贴进来") from exc

    try:
        reader = PdfReader(pdf_path)
        pages = [(page.extract_text() or "") for page in reader.pages]
    except Exception as exc:  # noqa: BLE001  pypdf 对坏文件抛的异常类型很杂
        raise ResumeStoreError(f"读不了这个 PDF：{exc}") from exc
    return normalize_text("\n".join(pages))


def _stem(name: str) -> str:
    base = os.path.basename(str(name or "").strip())
    return os.path.splitext(base)[0] or "resume"


def store(source: str) -> dict:
    """复制 PDF 进简历目录并抽文本。返回两个路径 + 是否需要用户补文本。"""
    path = str(source or "").strip()
    if not path:
        raise ResumeStoreError("没有选择文件")
    if not os.path.isfile(path):
        raise ResumeStoreError(f"文件不存在: {path}")
    if os.path.splitext(path)[1].lower() != ".pdf":
        raise ResumeStoreError("简历附件必须是 PDF（邮件只允许带 PDF）")

    target_dir = resumes_dir()
    try:
        os.makedirs(target_dir, exist_ok=True)
    except OSError as exc:
        raise ResumeStoreError(f"建简历目录失败: {exc}") from exc

    stem = _stem(path)
    pdf_path = os.path.join(target_dir, f"{stem}.pdf")
    text_path = os.path.join(target_dir, f"{stem}.txt")
    try:
        if os.path.abspath(path) != os.path.abspath(pdf_path):
            shutil.copy2(path, pdf_path)
    except OSError as exc:
        raise ResumeStoreError(f"复制简历失败: {exc}") from exc

    text = extract_text(pdf_path)
    usable = len(text) >= MIN_USABLE_CHARS
    if usable:
        text = text[:MAX_RESUME_CHARS]
        try:
            with open(text_path, "w", encoding="utf-8") as f:
                f.write(text)
        except OSError as exc:
            raise ResumeStoreError(f"写文本失败: {exc}") from exc

    return {
        "label": stem,
        "path": text_path,      # AI 读这个
        "pdf": pdf_path,        # 附件用它
        "chars": len(text),
        "needs_text": not usable,
    }


def save_text(text_path: str, text: str) -> dict:
    """用户手填的简历文本（扫描件 PDF 的兜底）。"""
    path = str(text_path or "").strip()
    if not path:
        raise ResumeStoreError("缺少简历路径")
    body = normalize_text(text)
    if len(body) < 50:
        raise ResumeStoreError(f"内容太短（{len(body)} 字），AI 读不出有效信息")
    body = body[:MAX_RESUME_CHARS]
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            f.write(body)
    except OSError as exc:
        raise ResumeStoreError(f"写入失败: {exc}") from exc
    return {"path": path, "chars": len(body)}


def remove(path: str) -> int:
    """删掉简历目录里的文本与同名 PDF。只动这个目录。"""
    text = str(path or "").strip()
    if not text:
        return 0
    target_dir = os.path.abspath(resumes_dir())
    stem = os.path.splitext(os.path.abspath(text))[0]
    if not stem.startswith(target_dir + os.sep):
        return 0
    removed = 0
    for candidate in (stem + ".txt", stem + ".pdf"):
        try:
            if os.path.isfile(candidate):
                os.remove(candidate)
                removed += 1
        except OSError:
            continue
    return removed
