"""简历上传：PDF 抽取、中文空格清理、扫描件降级、上传接口。"""
import os
import tempfile
import unittest
from unittest import mock

import server.app as server_app
from src.ai import resume_store


def _text(**kw):
    return kw


class TestNormalize(unittest.TestCase):
    def test_removes_spaces_between_cjk(self):
        """PDF 逐字符定位会在中文之间留空格：「张 三」→「张三」。"""
        self.assertEqual(resume_store.normalize_text("张 三"), "张三")

    def test_keeps_spaces_between_latin_words(self):
        self.assertEqual(resume_store.normalize_text("Agent RAG 工程"), "Agent RAG 工程")

    def test_collapses_excessive_blank_lines(self):
        self.assertEqual(resume_store.normalize_text("a\n\n\n\nb"), "a\n\nb")

    def test_strips_trailing_spaces(self):
        self.assertEqual(resume_store.normalize_text("第一行   \n第二行"), "第一行\n第二行")


class TestStore(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.src_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.src_dir.cleanup)
        patcher = mock.patch.object(resume_store, "resumes_dir", lambda: self.tmp.name)
        patcher.start()
        self.addCleanup(patcher.stop)

    def _pdf(self, name="resume.pdf", size=10):
        path = os.path.join(self.src_dir.name, name)
        with open(path, "wb") as f:
            f.write(b"%PDF-1.4\n" + b"x" * size)
        return path

    def test_rejects_non_pdf(self):
        path = os.path.join(self.src_dir.name, "resume.md")
        with open(path, "w", encoding="utf-8") as f:
            f.write("x" * 100)
        with self.assertRaises(resume_store.ResumeStoreError):
            resume_store.store(path)

    def test_rejects_missing_file(self):
        with self.assertRaises(resume_store.ResumeStoreError):
            resume_store.store(os.path.join(self.src_dir.name, "nope.pdf"))

    def test_copies_pdf_and_writes_text(self):
        src = self._pdf()
        long_text = "张三 Agent 开发工程师 " * 40
        with mock.patch.object(resume_store, "extract_text", lambda p: long_text):
            out = resume_store.store(src)
        self.assertTrue(os.path.isfile(out["pdf"]))
        self.assertTrue(os.path.isfile(out["path"]))
        self.assertFalse(out["needs_text"])
        self.assertTrue(out["path"].endswith(".txt"))
        self.assertTrue(out["pdf"].endswith(".pdf"))
        self.assertEqual(os.path.splitext(out["path"])[0], os.path.splitext(out["pdf"])[0],
                         "两个文件必须同名不同后缀，pdf_for_entry 靠这个找附件")

    def test_scanned_pdf_needs_text(self):
        src = self._pdf()
        with mock.patch.object(resume_store, "extract_text", lambda p: "   "):
            out = resume_store.store(src)
        self.assertTrue(out["needs_text"])
        self.assertFalse(os.path.exists(out["path"]),
                         "抽不出字就别写空文件，否则 AI 会读到空简历还以为配置好了")

    def test_truncates_to_resume_limit(self):
        src = self._pdf()
        with mock.patch.object(resume_store, "extract_text", lambda p: "字" * 9000):
            out = resume_store.store(src)
        body = open(out["path"], encoding="utf-8").read()
        self.assertLessEqual(len(body), resume_store.MAX_RESUME_CHARS)


class TestSaveText(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        patcher = mock.patch.object(resume_store, "resumes_dir", lambda: self.tmp.name)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_writes_text_file(self):
        path = os.path.join(self.tmp.name, "r.txt")
        res = resume_store.save_text(path, "张三，Agent 开发，" * 10)
        self.assertGreater(res["chars"], 50)
        self.assertTrue(os.path.isfile(path))

    def test_rejects_too_short(self):
        with self.assertRaises(resume_store.ResumeStoreError):
            resume_store.save_text(os.path.join(self.tmp.name, "r.txt"), "太短")


class TestRemove(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        patcher = mock.patch.object(resume_store, "resumes_dir", lambda: self.tmp.name)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_removes_txt_and_pdf(self):
        stem = os.path.join(self.tmp.name, "r")
        for ext in (".txt", ".pdf"):
            with open(stem + ext, "wb") as f:
                f.write(b"x")
        self.assertEqual(resume_store.remove(stem + ".txt"), 2)
        self.assertFalse(os.path.exists(stem + ".txt"))
        self.assertFalse(os.path.exists(stem + ".pdf"))

    def test_ignores_files_outside_dir(self):
        outside = tempfile.NamedTemporaryFile(suffix=".txt", delete=False)
        outside.close()
        self.addCleanup(lambda: os.path.exists(outside.name) and os.remove(outside.name))
        self.assertEqual(resume_store.remove(outside.name), 0)
        self.assertTrue(os.path.exists(outside.name))


class TestUploadEndpoint(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.saved = {}
        self.patches = [
            mock.patch.object(server_app, "_pick_file", lambda title, filt: ""),
            mock.patch.object(resume_store, "resumes_dir", lambda: self.tmp.name),
            mock.patch("src.config.save_ai_resumes",
                       lambda rows, default=None: self.saved.update({"rows": rows}) or True),
            mock.patch.object(server_app, "_ai_config_snapshot", lambda: {
                "resumes": [{"label": "旧简历", "path": "/x/old.md", "keywords": []}],
                "default_resume": "旧简历",
            }),
        ]
        for p in self.patches:
            p.start()
            self.addCleanup(p.stop)

    def test_cancel_returns_cancelled_not_error(self):
        res = server_app.api_ai_resume_upload()
        self.assertTrue(res.cancelled)
        self.assertTrue(res.ok, "取消不是失败，别让界面弹红框")

    def test_upload_appends_entry(self):
        src = os.path.join(self.tmp.name, "新简历.pdf")
        with open(src, "wb") as f:
            f.write(b"%PDF-1.4\n")
        with mock.patch.object(server_app, "_pick_file", lambda t, f: src), \
             mock.patch.object(resume_store, "extract_text", lambda p: "字" * 500):
            res = server_app.api_ai_resume_upload()
        self.assertTrue(res.ok)
        self.assertIsNotNone(res.entry)
        self.assertFalse(res.needs_text)
        rows = self.saved["rows"]
        self.assertEqual(len(rows), 2)
        self.assertIn("新简历", [r["label"] for r in rows])

    def test_reupload_same_name_replaces_entry(self):
        src = os.path.join(self.tmp.name, "旧简历.pdf")
        with open(src, "wb") as f:
            f.write(b"%PDF-1.4\n")
        with mock.patch.object(server_app, "_pick_file", lambda t, f: src), \
             mock.patch.object(resume_store, "extract_text", lambda p: "字" * 500):
            server_app.api_ai_resume_upload()
        self.assertEqual(len(self.saved["rows"]), 1, "同名简历重传应该更新而不是堆两条")


if __name__ == "__main__":
    unittest.main()
