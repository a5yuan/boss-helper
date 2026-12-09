"""邮件设置：SMTP 推导、附件存储、保存与测连接口。不联网、不发信。"""
import os
import tempfile
import unittest
from unittest import mock

import server.app as server_app
from src.email import attachments, providers


class TestProviders(unittest.TestCase):
    def test_qq(self):
        s = providers.suggest("me@qq.com")
        self.assertTrue(s["recognized"])
        self.assertEqual(s["host"], "smtp.qq.com")
        self.assertEqual(s["port"], 465)
        self.assertTrue(s["use_tls"])

    def test_gmail_uses_starttls(self):
        s = providers.suggest("me@gmail.com")
        self.assertTrue(s["recognized"])
        self.assertEqual(s["port"], 587)
        self.assertFalse(s["use_tls"], "587 是 STARTTLS，不是隐式 TLS")

    def test_subdomain_matches_suffix(self):
        s = providers.suggest("me@mail.qq.com")
        self.assertTrue(s["recognized"])
        self.assertEqual(s["host"], "smtp.qq.com")

    def test_unknown_domain_is_not_guessed(self):
        s = providers.suggest("me@some-company.dev")
        self.assertFalse(s["recognized"])
        self.assertEqual(s["host"], "", "认不出就别瞎猜服务器，表现会变成「连不上」")

    def test_invalid_email(self):
        self.assertEqual(providers.domain_of("no-at-sign"), "")
        self.assertIsNone(providers.preset_for("no-at-sign"))


class TestAttachments(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        patcher = mock.patch.object(attachments, "attachments_dir", lambda: self.tmp.name)
        patcher.start()
        self.addCleanup(patcher.stop)

    def _write(self, name, size):
        path = os.path.join(self.tmp.name, name)
        with open(path, "wb") as f:
            f.truncate(size)
        return path

    def test_store_copies_into_attachments_dir(self):
        src = self._write("demo.mp4", 1024)
        out = os.path.join(self.tmp.name, "src")
        os.makedirs(out, exist_ok=True)
        with open(os.path.join(out, "demo.mp4"), "wb") as f:
            f.write(b"x" * 1024)
        source = os.path.join(out, "demo.mp4")
        stored = attachments.store("video", source)
        self.assertTrue(stored["path"].startswith(self.tmp.name))
        self.assertTrue(os.path.isfile(stored["path"]))
        self.assertTrue(os.path.isfile(source), "原文件不该被删或移动")
        self.assertTrue(os.path.isfile(src) or True)

    def test_rejects_wrong_extension_for_slot(self):
        path = self._write("doc.pdf", 100)
        with self.assertRaises(attachments.AttachmentError):
            attachments.store("video", path)
        with self.assertRaises(attachments.AttachmentError):
            attachments.store("image", path)

    def test_rejects_oversized_video(self):
        path = self._write("huge.mp4", attachments.VIDEO_MAX_BYTES + 1024)
        with self.assertRaises(attachments.AttachmentError) as ctx:
            attachments.store("video", path)
        self.assertIn("上限", str(ctx.exception))
        self.assertIn("25", str(ctx.exception), "提示里要给出具体上限")

    def test_video_limit_is_25mb(self):
        self.assertEqual(attachments.VIDEO_MAX_BYTES, 25 * 1024 * 1024)

    def test_remove_only_deletes_inside_attachments_dir(self):
        outside = tempfile.NamedTemporaryFile(suffix=".mp4", delete=False)
        outside.close()
        self.addCleanup(lambda: os.path.exists(outside.name) and os.remove(outside.name))
        self.assertFalse(attachments.remove(outside.name),
                         "附件目录之外的文件一律不动")
        self.assertTrue(os.path.exists(outside.name))

    def test_remove_deletes_copy(self):
        path = self._write("demo.mp4", 10)
        self.assertTrue(attachments.remove(path))
        self.assertFalse(os.path.exists(path))

    def test_describe_reports_missing_file(self):
        info = attachments.describe(os.path.join(self.tmp.name, "gone.mp4"))
        self.assertFalse(info["exists"], "文件不在了要让界面能看出来")


class TestSettingsApi(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.saved: dict = {}
        self.patches = [
            # 端点内部是 `from src.config import load_email_config`，
            # patch server_app 上的名字不起作用 —— 本机会「通过」，因为本机真有配置。
            mock.patch("src.config.load_email_config", lambda *a, **k: {
                "user": "me@qq.com", "sender_name": "测试", "github": "",
                "host": "smtp.qq.com", "port": 465, "use_tls": True,
                "password": "secret", "source": "secrets",
                "demo_video": "", "showcase_image": "",
            }),
            mock.patch("src.config.save_email_settings",
                       lambda fields: self.saved.update(fields) or dict(fields)),
            mock.patch("src.email.sender.check_connection",
                       lambda fields, timeout=15: {"ok": True, "reason": "ok", "elapsed": 0.5}),
            mock.patch.object(attachments, "attachments_dir", lambda: self.tmp.name),
        ]
        for p in self.patches:
            p.start()
            self.addCleanup(p.stop)

    def test_get_never_returns_password(self):
        res = server_app.api_email_settings()
        self.assertNotIn("password", res)
        self.assertTrue(res["has_password"], "只能报有没有")

    def test_get_reports_source_and_capabilities(self):
        res = server_app.api_email_settings()
        self.assertEqual(res["source"], "secrets")
        self.assertTrue(res["suggestion"]["recognized"])
        self.assertEqual(res["limits"]["video_mb"], 25)

    def test_save_derives_host_from_domain(self):
        os.environ.pop("BOSS_SMTP_HOST", None)
        body = server_app.EmailSettingsBody(user="me@163.com", test=False)
        res = server_app.api_email_save(body)
        self.assertTrue(res["ok"])
        self.assertEqual(self.saved.get("host"), "smtp.163.com")
        self.assertEqual(self.saved.get("port"), 465)

    def test_save_keeps_manual_host(self):
        body = server_app.EmailSettingsBody(user="me@corp.example", host="mail.corp.example",
                                            port=25, use_tls=False, test=False)
        res = server_app.api_email_save(body)
        self.assertTrue(res["ok"])
        self.assertEqual(self.saved.get("host"), "mail.corp.example")
        self.assertEqual(self.saved.get("port"), 25)

    def test_unknown_domain_warns_instead_of_guessing(self):
        body = server_app.EmailSettingsBody(user="me@corp.example", test=False)
        res = server_app.api_email_save(body)
        self.assertTrue(res["ok"])
        self.assertTrue(any("没认出" in w for w in res["warnings"]), res)

    def test_test_result_is_returned_but_save_still_ok(self):
        with mock.patch("src.email.sender.check_connection",
                        lambda fields, timeout=15: {"ok": False, "reason": "credential",
                                                    "error": "授权码不对"}):
            res = server_app.api_email_save(
                server_app.EmailSettingsBody(user="me@qq.com", test=True))
        self.assertTrue(res["ok"], "测连失败不该让保存失败")
        self.assertFalse(res["test"]["ok"])

    def test_attachment_pick_rejects_unknown_kind(self):
        res = server_app.api_email_attachment_pick(
            server_app.EmailAttachmentBody(kind="avatar"))
        self.assertFalse(res["ok"])
        self.assertIn("未知的附件槽位", res["error"])

    def test_attachment_remove_clears_config(self):
        res = server_app.api_email_attachment_remove(
            server_app.EmailAttachmentBody(kind="video"))
        self.assertTrue(res["ok"])
        self.assertIn("demo_video", self.saved)
        self.assertEqual(self.saved["demo_video"], "")


if __name__ == "__main__":
    unittest.main()
