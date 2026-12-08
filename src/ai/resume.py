"""简历读取：只支持纯文本（md / txt）。

PDF / docx 请先转成文本再放进来——解析二进制格式要额外依赖，不值得。
"""
import os

MAX_RESUME_CHARS = 6000


class ResumeError(Exception):
    pass


def load_resume(path: str) -> str:
    if not path:
        raise ResumeError("未配置简历路径（ai.resume_path 或 --resume）")
    if not os.path.exists(path):
        # 说清是「路径失效」而不是「简历内容为空」：这两种情况下模型都筛不出东西，
        # 但只有一种需要用户去重新选文件。
        raise ResumeError(
            f"简历文件找不到了（路径失效，不是简历内容为空）: {path}\n"
            "文件可能被移动、改名或删除，请在设置里重新选择简历文件。"
        )
    with open(path, "r", encoding="utf-8") as f:
        text = f.read()
    text = text.strip()
    if len(text) < 50:
        raise ResumeError(f"简历内容太短（{len(text)} 字），检查一下文件是否写错了")
    if len(text) > MAX_RESUME_CHARS:
        text = text[:MAX_RESUME_CHARS] + "\n...(已截断)"
    return text


def resume_digest(text: str, limit: int = 1500) -> str:
    """给模型看的简历摘要：压掉多余空行，控制长度。"""
    lines = [ln.rstrip() for ln in text.splitlines()]
    packed, blank = [], False
    for ln in lines:
        if not ln.strip():
            if not blank:
                packed.append("")
            blank = True
        else:
            packed.append(ln)
            blank = False
    out = "\n".join(packed).strip()
    return out[:limit]


# ---------- 简历库：按岗位方向选不同简历 ----------

class ResumeLibrary:
    """多份简历 + 关键词路由。

    每份简历配一组 keywords；挑简历时按「标题权重 3 / 技能 2 / JD 1」
    统计命中关键词的种类数，命中最多者胜出，平局或零命中走 default。
    """

    def __init__(self, entries: list, default_label: str | None = None):
        self.entries = [e for e in entries if e.get("path")]
        if not self.entries:
            raise ResumeError("简历库为空，请在 config.yaml 的 ai.resumes 里配置")
        labels = [e["label"] for e in self.entries]
        self.default_label = default_label if default_label in labels else labels[0]
        self._cache = {}

    @classmethod
    def from_config(cls, ai_cfg: dict) -> "ResumeLibrary":
        return cls(ai_cfg.get("resumes") or [], ai_cfg.get("default_resume"))

    def labels(self) -> list:
        return [e["label"] for e in self.entries]

    def load(self, label: str) -> str:
        if label in self._cache:
            return self._cache[label]
        entry = next((e for e in self.entries if e["label"] == label), self.entries[0])
        text = load_resume(entry["path"])
        self._cache[entry["label"]] = text
        return text

    def digest(self) -> str:
        """整库指纹：任一份简历内容变化都会改变它。"""
        import hashlib
        h = hashlib.sha256()
        for e in self.entries:
            h.update(e["label"].encode("utf-8"))
            h.update(self.load(e["label"]).encode("utf-8"))
        return h.hexdigest()[:12]

    @staticmethod
    def _score(keywords: list, title: str, skills: str, jd: str) -> int:
        title, skills, jd = (title or "").lower(), (skills or "").lower(), (jd or "").lower()
        score = 0
        for kw in keywords:
            kw = (kw or "").lower()
            if not kw:
                continue
            if kw in title:
                score += 3
            if kw in skills:
                score += 2
            if kw in jd:
                score += 1
        return score

    def pick_entry(self, job: dict) -> dict:
        """按关键词打分挑一份简历，返回条目本身（不读文件）。

        邮件发送只需要 ``path``（换成同名 PDF 当附件），不需要正文，
        所以拆出这一步，避免为了选路径而读整份简历。
        """
        job = job if isinstance(job, dict) else {}
        title = job.get("title") or ""
        skills = "、".join(job.get("skills") or [])
        jd = job.get("jd") or ""
        best_entry, best_score = None, 0
        for entry in self.entries:
            s = self._score(entry.get("keywords") or [], title, skills, jd)
            if s > best_score:
                best_entry, best_score = entry, s
        if best_entry is None:
            # 平局或零命中走默认简历；默认标签失效时 __init__ 已回落到第一条
            best_entry = next(
                (e for e in self.entries if e["label"] == self.default_label),
                self.entries[0],
            )
        return best_entry

    def pick(self, job: dict) -> tuple:
        """返回 (label, 简历正文)。"""
        entry = self.pick_entry(job)
        return entry["label"], self.load(entry["label"])
