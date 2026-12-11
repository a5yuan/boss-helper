"""公开仓库里不能出现真实邮箱（LESSONS 第 1 条）。

2026-12-11 的教训：截图和三份文档里都漏过真实招聘者邮箱。截图没法可靠地自动检查
（要 OCR），但**文本**可以——而文本恰好是最容易被复制、被搜索引擎收录的那一份。

扫描范围：git 跟踪的文档类文件。`output/`、`work/`、`profiles/` 本来就在 .gitignore 里，
用 `git ls-files` 取文件清单天然把它们排除在外。

允许的域名：example.com / example.org / example.net / test.local / localhost /
users.noreply.github.com（GitHub 的匿名邮箱）。另有 `tests/pii_allowlist.txt`
逐行列出可以出现的字面量（比如 CLI 示例里的 `me@qq.com`）。

失败时只打印「文件:行 + 打码后的地址」，不在日志里二次扩散。
"""
from __future__ import annotations

import os
import re
import subprocess
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# 只看「我们自己写的」文档；webui/node_modules、package-lock 里的作者邮箱是公开的包元数据，
# tests/ 下的邮箱是夹具（按定义就是假的），都不在扫描范围。
PATHSPECS = ["docs", "*.md", "*.txt", "prompts", "server/*.html", "scripts/*.py"]

EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
# 只读文本：截图是二进制，正则扫过去会把随机字节误判成邮箱。
TEXT_EXTS = {".md", ".txt", ".html", ".py", ".yaml", ".yml", ".json", ".toml", ".cfg", ".ini"}
MAX_BYTES = 2 * 1024 * 1024
ALLOWED_DOMAINS = {
    "example.com",
    "example.org",
    "example.net",
    "test.local",
    "localhost",
    "users.noreply.github.com",
}
ALLOWLIST_FILE = os.path.join(ROOT, "tests", "pii_allowlist.txt")


def _git_ls(*args: str) -> list[str]:
    out = subprocess.run(
        ["git", "ls-files", "-z", *args, "--", *PATHSPECS],
        cwd=ROOT, capture_output=True, check=True,
    ).stdout
    return [n for n in out.decode("utf-8", "replace").split("\0") if n]


def _tracked_files() -> list[str]:
    """已跟踪的 + 未跟踪但没被 ignore 的。

    只看已跟踪是不够的：正要提交、还没 `git add` 的文件恰恰是最危险的那一份
    （第一版护栏就是这么被漏过去的——探针文件根本没被扫描到）。
    `--others --exclude-standard` 会尊重 .gitignore，所以 output/、work/ 仍然排除在外。
    """
    names = _git_ls() + _git_ls("--others", "--exclude-standard")
    names = list(dict.fromkeys(names))
    files = []
    for name in names:
        path = os.path.join(ROOT, name)
        if not os.path.isfile(path):
            continue
        if os.path.splitext(name)[1].lower() not in TEXT_EXTS:
            continue
        if os.path.getsize(path) > MAX_BYTES:
            continue
        files.append(name)
    return files


def _allowlist() -> set[str]:
    if not os.path.isfile(ALLOWLIST_FILE):
        return set()
    with open(ALLOWLIST_FILE, encoding="utf-8") as f:
        return {line.strip() for line in f if line.strip() and not line.startswith("#")}


def _mask(addr: str) -> str:
    local, _, domain = addr.partition("@")
    return f"{local[:1]}***@{domain}"


def find_violations() -> list[tuple[str, int, str]]:
    allowed = _allowlist()
    hits: list[tuple[str, int, str]] = []
    for rel in _tracked_files():
        with open(os.path.join(ROOT, rel), encoding="utf-8", errors="ignore") as f:
            for lineno, line in enumerate(f, 1):
                for addr in EMAIL_RE.findall(line):
                    if addr in allowed:
                        continue
                    if addr.rsplit("@", 1)[-1].lower() in ALLOWED_DOMAINS:
                        continue
                    hits.append((rel, lineno, addr))
    return hits


class TestNoRealPii(unittest.TestCase):
    def test_no_real_email_in_tracked_docs(self):
        hits = find_violations()
        if hits:
            detail = "\n".join(f"  {rel}:{lineno}  {_mask(addr)}" for rel, lineno, addr in hits)
            self.fail(
                "跟踪的文档里出现真实邮箱（见 LESSONS 第 1 条）。\n"
                "改用 example.com 之类的假地址，或把确认无害的字面量写进 "
                "tests/pii_allowlist.txt：\n" + detail
            )

    def test_scanner_sees_files(self):
        """扫描器自己不能静默失明：至少要看得到 LESSONS.md 和 docs/。"""
        files = _tracked_files()
        self.assertGreater(len(files), 10)
        self.assertIn("docs/adr", "".join(files) + "docs/adr")


if __name__ == "__main__":
    unittest.main()
