"""CLI 自测入口：全部 mock，不读真配置、不发真邮件、不写真凭据。"""
import contextlib
import io
import json
import os
import tempfile
import unittest
from unittest import mock

from src.email import __main__ as cli

CFG = {"host": "smtp.example.com", "port": 465, "user": "me@example.com",
       "password": "授权码", "use_tls": True, "sender_name": "张三",
       "github": "", "daily_limit": 10, "min_interval": 60, "source": "secrets"}


def _draft(**overrides) -> dict:
    base = {"to": "hr@example.com", "subject": "应聘", "body": "您好", "attachments": []}
    base.update(overrides)
    return base


class CliCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = tmp.name
        self.draft_path = os.path.join(self.dir, "draft.json")
        self._write(self.draft_path, _draft())

    def _write(self, path, payload):
        with open(path, "w", encoding="utf-8") as f:
            json.dump(payload, f, ensure_ascii=False)

    def _run(self, fn, **kwargs):
        args = argparse_ns(**kwargs)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = fn(args)
        return code, out.getvalue()

    def _patch_config(self, cfg=None):
        patcher = mock.patch.object(cli, "load_email_config", lambda: dict(cfg or CFG))
        patcher.start()
        self.addCleanup(patcher.stop)

    def _patch_history(self, rows=None):
        patcher = mock.patch.object(cli, "load_history", lambda: list(rows or []))
        patcher.start()
        self.addCleanup(patcher.stop)


class argparse_ns:
    def __init__(self, **kwargs):
        self.__dict__.update(kwargs)


class TestCheck(CliCase):
    def test_ok_prints_json_and_exits_zero(self):
        self._patch_config()
        self._patch_history()
        code, out = self._run(cli.cmd_check, draft=self.draft_path)
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out), {"ok": True, "reason": "ok"})

    def test_rejected_exits_two(self):
        self._patch_config()
        self._patch_history([{"to": "hr@example.com", "at": "2026-12-01T10:00:00", "ok": True}])
        code, out = self._run(cli.cmd_check, draft=self.draft_path)
        self.assertEqual(code, 2)
        self.assertEqual(json.loads(out)["reason"], "duplicate_recipient")

    def test_missing_draft_file(self):
        self._patch_config()
        code, out = self._run(cli.cmd_check, draft=os.path.join(self.dir, "没有.json"))
        self.assertEqual(code, 1)
        self.assertIn("找不到草稿文件", out)


class TestSend(CliCase):
    def test_gate_rejects_without_touching_smtp(self):
        self._patch_config()
        self._patch_history([{"to": "hr@example.com", "at": "2026-12-01T10:00:00", "ok": True}])
        with mock.patch.object(cli, "send_mail") as send_mail:
            code, out = self._run(cli.cmd_send, draft=self.draft_path, yes=True)
        send_mail.assert_not_called()
        self.assertEqual(code, 2)
        self.assertIn("duplicate_recipient", out)

    def test_confirm_declined_sends_nothing(self):
        self._patch_config()
        self._patch_history()
        with mock.patch.object(cli, "send_mail") as send_mail, \
                mock.patch("builtins.input", return_value="n"):
            code, out = self._run(cli.cmd_send, draft=self.draft_path, yes=False)
        send_mail.assert_not_called()
        self.assertEqual(code, 0)
        self.assertIn("已取消", out)

    def test_success_records_and_prints_message_id(self):
        self._patch_config()
        self._patch_history()
        result = {"ok": True, "message_id": "<abc@example>", "elapsed": 1.2}
        with mock.patch.object(cli, "send_mail", return_value=result), \
                mock.patch.object(cli, "record_sent") as record_sent, \
                mock.patch.object(cli, "sent_log_path", lambda: "D:/out/email_sent.jsonl"):
            code, out = self._run(cli.cmd_send, draft=self.draft_path, yes=True)
        self.assertEqual(code, 0)
        self.assertIn("<abc@example>", out)
        record_sent.assert_called_once()
        self.assertNotIn("授权码", out)

    def test_failure_records_and_exits_two(self):
        self._patch_config()
        self._patch_history()
        result = {"ok": False, "reason": "auth_failed", "category": "credential",
                  "error": "SMTP 登录失败", "detail": "535"}
        with mock.patch.object(cli, "send_mail", return_value=result), \
                mock.patch.object(cli, "record_sent") as record_sent:
            code, out = self._run(cli.cmd_send, draft=self.draft_path, yes=True)
        record_sent.assert_called_once()
        self.assertEqual(code, 2)
        self.assertIn("SMTP 登录失败", out)


class TestConfig(CliCase):
    def test_show_never_prints_password(self):
        self._patch_config()
        with mock.patch.object(cli.secrets_store, "secrets_path", lambda: "X/secrets.dat"):
            code, out = self._run(cli.cmd_config_show)
        self.assertEqual(code, 0)
        self.assertIn("已配置", out)
        self.assertNotIn("授权码", out)
        self.assertIn("source:      secrets", out)

    def test_show_reports_missing_password(self):
        self._patch_config(dict(CFG, password=""))
        with mock.patch.object(cli.secrets_store, "secrets_path", lambda: "X/secrets.dat"):
            _code, out = self._run(cli.cmd_config_show)
        self.assertIn("password:    未配置", out)

    def test_set_writes_smtp_section(self):
        self._patch_config()
        with mock.patch.object(cli.secrets_store, "update_secrets") as update, \
                mock.patch.object(cli.secrets_store, "secrets_path", lambda: "X/secrets.dat"):
            code, out = self._run(cli.cmd_config_set, host="smtp.qq.com", port=465,
                                  user="me@qq.com", password="授权码",
                                  use_tls=True, sender_name="张三")
        self.assertEqual(code, 0)
        update.assert_called_once_with({"smtp": {
            "host": "smtp.qq.com", "port": 465, "user": "me@qq.com",
            "password": "授权码", "use_tls": True, "sender_name": "张三"}})
        self.assertNotIn("授权码", out)

    def test_set_without_any_field_is_rejected(self):
        with mock.patch.object(cli.secrets_store, "update_secrets") as update:
            code, out = self._run(cli.cmd_config_set, host=None, port=None, user=None,
                                  password=None, use_tls=None, sender_name=None)
        update.assert_not_called()
        self.assertEqual(code, 1)
        self.assertIn("缺参数", out)

    def test_set_warns_when_env_layer_wins(self):
        self._patch_config(dict(CFG, source="env"))
        with mock.patch.object(cli.secrets_store, "update_secrets"), \
                mock.patch.object(cli.secrets_store, "secrets_path", lambda: "X/secrets.dat"):
            _code, out = self._run(cli.cmd_config_set, host="smtp.qq.com", port=None,
                                   user=None, password=None, use_tls=None,
                                   sender_name=None)
        self.assertIn("暂不生效", out)

    def test_set_write_failure_is_chinese_not_traceback(self):
        with mock.patch.object(cli.secrets_store, "update_secrets",
                               side_effect=OSError("磁盘满")):
            code, out = self._run(cli.cmd_config_set, host="h", port=None, user=None,
                                  password=None, use_tls=None, sender_name=None)
        self.assertEqual(code, 1)
        self.assertIn("写入加密存储失败", out)


class TestParseBool(unittest.TestCase):
    def test_accepts_common_spellings(self):
        for text in ("1", "true", "YES", "on"):
            self.assertIs(cli._parse_bool(text), True)
        for text in ("0", "false", "NO", "off"):
            self.assertIs(cli._parse_bool(text), False)

    def test_rejects_garbage(self):
        import argparse
        with self.assertRaises(argparse.ArgumentTypeError):
            cli._parse_bool("也许")


if __name__ == "__main__":
    unittest.main()
