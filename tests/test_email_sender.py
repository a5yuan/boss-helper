"""SMTP 发送与发送记录：全部 mock，不发真邮件。"""
import os
import smtplib
import socket
import tempfile
import unittest
from datetime import datetime
from unittest import mock

from src.email import sender

CFG = {"host": "smtp.example.com", "port": 465, "user": "me@example.com",
       "password": "授权码", "use_tls": True}


def _draft(**overrides) -> dict:
    base = {"to": "hr@example.com", "subject": "应聘 后端工程师",
            "body": "您好，随信附上简历。", "attachments": []}
    base.update(overrides)
    return base


class _FakeSMTP:
    """记录构造参数与调用，不连网。"""

    instances: list["_FakeSMTP"] = []

    def __init__(self, host, port, timeout=None, context=None):
        self.host = host
        self.port = port
        self.timeout = timeout
        self.context = context
        self.started_tls = None
        self.logged_in = None
        self.sent = None
        self.quit_called = False
        _FakeSMTP.instances.append(self)

    def starttls(self, context=None):
        self.started_tls = context

    def login(self, user, password):
        self.logged_in = (user, password)

    def send_message(self, msg):
        self.sent = msg
        return {}

    def quit(self):
        self.quit_called = True


class SenderCase(unittest.TestCase):
    def setUp(self):
        _FakeSMTP.instances = []
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = self.tmp.name
        self.pdf = os.path.join(self.dir, "简历.pdf")
        with open(self.pdf, "wb") as f:
            f.write(b"%PDF-1.4 fake resume")

    def _patch_smtp(self, cls=_FakeSMTP):
        patcher = mock.patch.object(sender.smtplib, "SMTP_SSL", cls)
        patcher.start()
        self.addCleanup(patcher.stop)


class TestLocalChecks(SenderCase):
    def test_config_missing(self):
        for key in ("host", "user", "password"):
            with self.subTest(missing=key):
                cfg = dict(CFG)
                cfg[key] = ""
                result = sender.send_mail(_draft(), cfg)
                self.assertFalse(result["ok"])
                self.assertEqual(result["reason"], "config_missing")
                self.assertEqual(result["category"], "credential")

    def test_no_recipient(self):
        result = sender.send_mail(_draft(to=""), CFG)
        self.assertEqual((result["reason"], result["category"]), ("no_recipient", "draft"))

    def test_draft_invalid(self):
        for field in ("subject", "body"):
            with self.subTest(field=field):
                result = sender.send_mail(_draft(**{field: "  "}), CFG)
                self.assertEqual(result["reason"], "draft_invalid")
                self.assertEqual(result["category"], "draft")

    def test_attachment_missing(self):
        """f. 附件文件不存在：拒发，不能静默发空信。"""
        missing = os.path.join(self.dir, "不存在.pdf")
        result = sender.send_mail(_draft(attachments=[missing]), CFG)
        self.assertFalse(result["ok"])
        self.assertEqual(result["reason"], "attachment_missing")
        self.assertEqual(result["category"], "draft")

    def test_small_video_is_allowed(self):
        """2026-12-08 起：作品演示视频跟着简历发，但限体积。

        小视频（1.6MB 那种）放行；超过上限才拒。
        """
        video = os.path.join(self.dir, "demo.mp4")
        with open(video, "wb") as f:
            f.write(b"ftypmp42" * 1024)
        conn = mock.MagicMock()
        conn.send_message.return_value = {}   # 空 dict = 没有被拒收的收件人
        with mock.patch.object(sender, "_connect", return_value=conn),              mock.patch.object(sender, "_build_message", return_value=(object(), "mid")):
            result = sender.send_mail(_draft(attachments=[video]), CFG)
        self.assertTrue(result["ok"], result)
        self.assertNotIn("video_attachment", str(result.get("reason")))

    def test_oversized_video_is_rejected(self):
        """超过 10MB 的视频拒发，原因里要说明体积。"""
        video = os.path.join(self.dir, "huge.mp4")
        with open(video, "wb") as f:
            f.truncate(sender.VIDEO_MAX_BYTES + 1024)
        result = sender.send_mail(_draft(attachments=[video]), CFG)
        self.assertFalse(result["ok"])
        self.assertEqual(result["reason"], "video_too_large")
        self.assertIn("上限", result["error"])

    def test_non_pdf_attachment(self):
        path = os.path.join(self.dir, "notes.txt")
        with open(path, "w", encoding="utf-8") as f:
            f.write("x")
        result = sender.send_mail(_draft(attachments=[path]), CFG)
        self.assertEqual(result["reason"], "attachment_not_pdf")

    def test_more_than_one_pdf(self):
        second = os.path.join(self.dir, "另一份.pdf")
        with open(second, "wb") as f:
            f.write(b"%PDF-1.4")
        result = sender.send_mail(_draft(attachments=[self.pdf, second]), CFG)
        self.assertFalse(result["ok"])
        self.assertEqual(result["reason"], "draft_invalid")


class TestSuccessPath(SenderCase):
    def test_message_shape_and_message_id(self):
        """i. 断言 To / Subject / Message-ID / 附件与 payload，且返回的 id 等于 header。"""
        self._patch_smtp()
        result = sender.send_mail(_draft(attachments=[self.pdf]), CFG)

        self.assertTrue(result["ok"], result)
        client = _FakeSMTP.instances[0]
        self.assertEqual((client.host, client.port), ("smtp.example.com", 465))
        self.assertEqual(client.logged_in, ("me@example.com", "授权码"))
        self.assertTrue(client.quit_called)

        msg = client.sent
        self.assertEqual(msg["To"], "hr@example.com")
        self.assertEqual(msg["Subject"], "应聘 后端工程师")
        self.assertEqual(msg["Message-ID"], result["message_id"])
        body = msg.get_body(preferencelist=("plain",))
        self.assertIsNotNone(body)
        self.assertEqual(body.get_content().strip(), "您好，随信附上简历。")

        attachments = list(msg.iter_attachments())
        self.assertEqual(len(attachments), 1)
        self.assertEqual(attachments[0].get_filename(), "简历.pdf")
        self.assertEqual(attachments[0].get_content_type(), "application/pdf")
        self.assertEqual(attachments[0].get_content(), b"%PDF-1.4 fake resume")

    def test_elapsed_is_a_number(self):
        self._patch_smtp()
        result = sender.send_mail(_draft(), CFG)
        self.assertIsInstance(result["elapsed"], float)

    def test_starttls_on_non_465_port(self):
        self._patch_smtp()
        cfg = dict(CFG, port=587)
        with mock.patch.object(sender.smtplib, "SMTP", _FakeSMTP):
            result = sender.send_mail(_draft(), cfg)
        self.assertTrue(result["ok"], result)
        self.assertIsNotNone(_FakeSMTP.instances[0].started_tls)

    def test_plain_smtp_when_use_tls_false(self):
        self._patch_smtp()
        cfg = dict(CFG, use_tls=False)
        with mock.patch.object(sender.smtplib, "SMTP", _FakeSMTP):
            result = sender.send_mail(_draft(), cfg)
        self.assertTrue(result["ok"], result)
        self.assertIsNone(_FakeSMTP.instances[0].started_tls)


class TestFailures(SenderCase):
    def test_auth_failed(self):
        """h. 登录失败 → auth_failed / credential，error 是中文。"""
        class _AuthFail(_FakeSMTP):
            def login(self, user, password):
                raise smtplib.SMTPAuthenticationError(535, b"Authentication failed")

        self._patch_smtp(_AuthFail)
        result = sender.send_mail(_draft(), CFG)
        self.assertFalse(result["ok"])
        self.assertEqual(result["reason"], "auth_failed")
        self.assertEqual(result["category"], "credential")
        self.assertIn("登录失败", result["error"])
        self.assertNotIn("Authentication failed", result["error"])
        self.assertIn("Authentication failed", result["detail"])

    def test_network_error(self):
        class _NoConnect(_FakeSMTP):
            def __init__(self, *args, **kwargs):
                raise smtplib.SMTPConnectError(421, b"service not available")

        self._patch_smtp(_NoConnect)
        result = sender.send_mail(_draft(), CFG)
        self.assertEqual((result["reason"], result["category"]), ("network_error", "network"))

    def test_dns_error_is_network(self):
        class _Dns(_FakeSMTP):
            def __init__(self, *args, **kwargs):
                raise socket.gaierror("getaddrinfo failed")

        self._patch_smtp(_Dns)
        result = sender.send_mail(_draft(), CFG)
        self.assertEqual((result["reason"], result["category"]), ("network_error", "network"))

    def test_timeout_is_network(self):
        class _Timeout(_FakeSMTP):
            def login(self, user, password):
                raise TimeoutError("timed out")

        self._patch_smtp(_Timeout)
        result = sender.send_mail(_draft(), CFG)
        self.assertEqual(result["reason"], "network_error")

    def test_recipients_refused(self):
        class _Refused(_FakeSMTP):
            def send_message(self, msg):
                raise smtplib.SMTPRecipientsRefused({"hr@example.com": (550, b"no such user")})

        self._patch_smtp(_Refused)
        result = sender.send_mail(_draft(), CFG)
        self.assertEqual((result["reason"], result["category"]), ("recipient_refused", "recipient"))

    def test_send_message_returning_refused_dict(self):
        class _Partial(_FakeSMTP):
            def send_message(self, msg):
                return {"hr@example.com": (550, b"rejected")}

        self._patch_smtp(_Partial)
        result = sender.send_mail(_draft(), CFG)
        self.assertEqual(result["reason"], "recipient_refused")

    def test_unknown_error(self):
        class _Weird(_FakeSMTP):
            def send_message(self, msg):
                raise ValueError("怪错误")

        self._patch_smtp(_Weird)
        result = sender.send_mail(_draft(), CFG)
        self.assertEqual((result["reason"], result["category"]), ("unknown_error", "unknown"))
        self.assertIn("未知错误", result["error"])

    def test_quit_failure_is_silent(self):
        class _QuitFails(_FakeSMTP):
            def quit(self):
                raise smtplib.SMTPServerDisconnected("closed")

        self._patch_smtp(_QuitFails)
        result = sender.send_mail(_draft(), CFG)
        self.assertTrue(result["ok"], result)

    def test_no_retry_loop_in_source(self):
        """失败不自动重试：源码里不许出现 retry / 重试循环。"""
        with open(sender.__file__, "r", encoding="utf-8") as f:
            source = f.read()
        self.assertNotIn("while True", source)
        self.assertNotIn("max_retries", source)


class TestRecordAndHistory(SenderCase):
    def setUp(self):
        super().setUp()
        self.log = os.path.join(self.dir, "email_sent.jsonl")
        patcher = mock.patch.object(sender, "sent_log_path", lambda: self.log)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_record_one_row(self):
        now = datetime(2026, 12, 8, 9, 30, 26)
        sender.record_sent(_draft(), {"ok": True, "message_id": "<abc@example>"}, now=now)
        rows = sender.load_history()
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0], {"at": "2026-12-08T09:30:26", "to": "hr@example.com",
                                   "subject": "应聘 后端工程师", "ok": True,
                                   "reason": "ok", "category": "",
                                   "message_id": "<abc@example>"})

    def test_failed_send_is_recorded(self):
        sender.record_sent(_draft(), {"ok": False, "reason": "auth_failed",
                                      "category": "credential"})
        rows = sender.load_history()
        self.assertEqual(rows[0]["ok"], False)
        self.assertEqual(rows[0]["reason"], "auth_failed")
        self.assertEqual(rows[0]["category"], "credential")

    def test_recipient_failure_category_survives_roundtrip(self):
        """闸门靠 category 区分永久失败与临时失败，必须真的落盘。"""
        sender.record_sent(_draft(), {"ok": False, "reason": "recipient_refused",
                                      "category": "recipient"})
        self.assertEqual(sender.load_history()[0]["category"], "recipient")

    def test_ok_count(self):
        sender.record_sent(_draft(), {"ok": True, "message_id": "<1>"})
        sender.record_sent(_draft(), {"ok": False, "reason": "too_soon"})
        sender.record_sent(_draft(), {"ok": True, "message_id": "<2>"})
        rows = sender.load_history()
        self.assertEqual(sum(1 for r in rows if r["ok"]), 2)

    def test_bad_lines_are_skipped(self):
        sender.record_sent(_draft(), {"ok": True})
        with open(self.log, "a", encoding="utf-8") as f:
            f.write("不是 JSON\n[1, 2, 3]\n\n")
        rows = sender.load_history()
        self.assertEqual(len(rows), 1)

    def test_missing_file_returns_empty(self):
        self.assertEqual(sender.load_history(), [])

    def test_write_failure_does_not_raise(self):
        with mock.patch("builtins.open", side_effect=OSError("磁盘满")):
            sender.record_sent(_draft(), {"ok": True})


class TestSentLogPath(unittest.TestCase):
    """单独一个类：这里的 setUp 不 patch sent_log_path。"""

    def test_sent_log_path_uses_output_base_dir(self):
        with mock.patch.object(sender, "output_base_dir", lambda: "D:/out"):
            self.assertEqual(sender.sent_log_path(),
                             os.path.join("D:/out", "email_sent.jsonl"))


if __name__ == "__main__":
    unittest.main()
