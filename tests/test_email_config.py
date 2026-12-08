"""邮件配置：SMTP 凭据三层优先级、整层取一、默认值回落。不联网。"""
import os
import unittest
from unittest import mock

from src import config
from src.utils import secrets_store

_FILE_EMAIL = {
    "sender_name": "文件署名",
    "github": "https://github.com/example-user",
    "host": "smtp.file.example",
    "port": 587,
    "user": "file@example.com",
    "password": "file-pass",
    "use_tls": False,
    "daily_limit": 5,
    "min_interval": 30,
}
_SECRETS = {"smtp": {"host": "smtp.secrets.example", "port": 465,
                     "user": "secrets@example.com", "password": "secrets-pass",
                     "use_tls": True, "sender_name": "加密署名"}}
_ENV = {"BOSS_SMTP_HOST": "smtp.env.example", "BOSS_SMTP_PORT": "2525",
        "BOSS_SMTP_USER": "env@example.com", "BOSS_SMTP_PASSWORD": "env-pass",
        "BOSS_SMTP_USE_TLS": "0", "BOSS_SMTP_SENDER_NAME": "环境署名"}


def _load(raw=None, secrets=None, env=None):
    """三层都换成测试值后跑 load_email_config（顺便清掉机器上真有的 BOSS_SMTP_*）。"""
    clean_env = {k: v for k, v in os.environ.items() if not k.startswith("BOSS_SMTP_")}
    clean_env.update(env or {})
    with mock.patch.object(config, "_read_yaml", lambda: {"email": raw or {}}), \
         mock.patch.object(secrets_store, "load_secrets", lambda: dict(secrets or {})), \
         mock.patch.dict(os.environ, clean_env, clear=True):
        return config.load_email_config()


class TestPriority(unittest.TestCase):
    def test_env_wins_over_secrets_and_file(self):
        cfg = _load(raw=_FILE_EMAIL, secrets=_SECRETS, env=_ENV)
        self.assertEqual(cfg["source"], "env")
        self.assertEqual(cfg["host"], "smtp.env.example")
        self.assertEqual(cfg["port"], 2525)
        self.assertEqual(cfg["user"], "env@example.com")
        self.assertEqual(cfg["password"], "env-pass")
        self.assertFalse(cfg["use_tls"])

    def test_secrets_wins_over_file(self):
        cfg = _load(raw=_FILE_EMAIL, secrets=_SECRETS)
        self.assertEqual(cfg["source"], "secrets")
        self.assertEqual(cfg["host"], "smtp.secrets.example")
        self.assertEqual(cfg["password"], "secrets-pass")
        self.assertTrue(cfg["use_tls"])

    def test_file_used_when_upper_layers_absent(self):
        cfg = _load(raw=_FILE_EMAIL)
        self.assertEqual(cfg["source"], "file")
        self.assertEqual(cfg["host"], "smtp.file.example")
        self.assertEqual(cfg["port"], 587)
        self.assertEqual(cfg["password"], "file-pass")

    def test_none_when_all_layers_empty(self):
        cfg = _load(raw={"sender_name": "只有署名"})
        self.assertEqual(cfg["source"], "none")
        self.assertEqual(cfg["host"], "")
        self.assertEqual(cfg["password"], "")
        self.assertEqual(cfg["port"], 465)
        self.assertTrue(cfg["use_tls"])


class TestWholeLayer(unittest.TestCase):
    """整层取一：命中哪层就整层用它的五项，不跨层拼装。"""

    def test_env_layer_does_not_borrow_password_from_file(self):
        cfg = _load(raw=_FILE_EMAIL, env={"BOSS_SMTP_HOST": "smtp.env.example"})
        self.assertEqual(cfg["source"], "env")
        self.assertEqual(cfg["host"], "smtp.env.example")
        self.assertEqual(cfg["user"], "", "不能把 config.yaml 的 user 拼到环境变量层上")
        self.assertEqual(cfg["password"], "")
        self.assertEqual(cfg["port"], 465, "环境变量层没给端口就用默认值，不借文件层")

    def test_secrets_layer_does_not_borrow_from_file(self):
        cfg = _load(raw=_FILE_EMAIL, secrets={"smtp": {"host": "smtp.secrets.example"}})
        self.assertEqual(cfg["source"], "secrets")
        self.assertEqual(cfg["host"], "smtp.secrets.example")
        self.assertEqual(cfg["password"], "")
        self.assertEqual(cfg["user"], "")

    def test_sender_name_falls_back_to_file_when_layer_lacks_it(self):
        """sender_name 是展示字段，不是凭据：选中层为空时回落 email.sender_name。"""
        cfg = _load(raw=_FILE_EMAIL, env={"BOSS_SMTP_HOST": "smtp.env.example"})
        self.assertEqual(cfg["source"], "env")
        self.assertEqual(cfg["sender_name"], "文件署名")

    def test_sender_name_prefers_selected_layer(self):
        cfg = _load(raw=_FILE_EMAIL, secrets=_SECRETS)
        self.assertEqual(cfg["sender_name"], "加密署名")

    def test_github_always_from_file(self):
        cfg = _load(raw=_FILE_EMAIL, secrets=_SECRETS, env=_ENV)
        self.assertEqual(cfg["source"], "env")
        self.assertEqual(cfg["github"], "https://github.com/example-user")


class TestDefaultsAndInvalid(unittest.TestCase):
    def test_daily_limit_and_min_interval_only_from_file(self):
        cfg = _load(raw=_FILE_EMAIL, secrets=_SECRETS)
        self.assertEqual(cfg["source"], "secrets")
        self.assertEqual(cfg["daily_limit"], 5)
        self.assertEqual(cfg["min_interval"], 30)

    def test_invalid_numbers_fall_back_to_defaults(self):
        raw = dict(_FILE_EMAIL, port="不是数字", daily_limit="很多", min_interval=None)
        cfg = _load(raw=raw)
        self.assertEqual(cfg["port"], 465)
        self.assertEqual(cfg["daily_limit"], 10)
        self.assertEqual(cfg["min_interval"], 60)

    def test_defaults_come_from_guard_module(self):
        from src.email.guard import DEFAULT_DAILY_LIMIT, DEFAULT_MIN_INTERVAL
        cfg = _load(raw={})
        self.assertEqual(cfg["daily_limit"], DEFAULT_DAILY_LIMIT)
        self.assertEqual(cfg["min_interval"], DEFAULT_MIN_INTERVAL)

    def test_out_of_range_port_falls_back(self):
        cfg = _load(raw=dict(_FILE_EMAIL, port=99999))
        self.assertEqual(cfg["port"], 465)

    def test_legacy_fields_still_present(self):
        """server/app.py 的邮件预览还依赖 sender_name / github。"""
        cfg = _load(raw=_FILE_EMAIL)
        for key in ("host", "port", "user", "password", "use_tls", "sender_name",
                    "github", "daily_limit", "min_interval", "source"):
            self.assertIn(key, cfg)


class TestMailboxUrl(unittest.TestCase):
    """mailbox_url 由选中层的 user 域名推出，前端发完信跳过去。"""

    def test_qq(self):
        cfg = _load(raw=dict(_FILE_EMAIL, user="me@qq.com"))
        self.assertEqual(cfg["mailbox_url"], "https://mail.qq.com/")

    def test_163(self):
        cfg = _load(raw=dict(_FILE_EMAIL, user="me@163.com"))
        self.assertEqual(cfg["mailbox_url"], "https://mail.163.com/")

    def test_126(self):
        cfg = _load(raw=dict(_FILE_EMAIL, user="me@126.com"))
        self.assertEqual(cfg["mailbox_url"], "https://mail.126.com/")

    def test_gmail(self):
        cfg = _load(raw=dict(_FILE_EMAIL, user="me@gmail.com"))
        self.assertEqual(cfg["mailbox_url"], "https://mail.google.com/")

    def test_unknown_domain_is_empty(self):
        cfg = _load(raw=dict(_FILE_EMAIL, user="me@company.example"))
        self.assertEqual(cfg["mailbox_url"], "")

    def test_empty_user_is_empty(self):
        cfg = _load(raw={"sender_name": "只有署名"})
        self.assertEqual(cfg["user"], "")
        self.assertEqual(cfg["mailbox_url"], "")

    def test_domain_is_case_insensitive(self):
        cfg = _load(raw=dict(_FILE_EMAIL, user="Me@QQ.COM"))
        self.assertEqual(cfg["mailbox_url"], "https://mail.qq.com/")

    def test_uses_selected_layer_user(self):
        """环境变量层胜出时，看的是它的 user，不是文件层的。"""
        cfg = _load(raw=dict(_FILE_EMAIL, user="file@qq.com"),
                    env={"BOSS_SMTP_USER": "env@163.com"})
        self.assertEqual(cfg["source"], "env")
        self.assertEqual(cfg["mailbox_url"], "https://mail.163.com/")


if __name__ == "__main__":
    unittest.main()
