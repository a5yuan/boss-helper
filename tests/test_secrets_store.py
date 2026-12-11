"""凭据存储层：加解密往返、坏文件降级、原子写、路径回退。不联网。"""
import os
import sys
import tempfile
import unittest
from unittest import mock

from src.utils import secrets_store

# 原始的 DPAPI 实现，必须在任何 patch 之前抓住
_ORIGINAL_PROTECT = secrets_store._protect
_ORIGINAL_UNPROTECT = secrets_store._unprotect


def _fake_protect(plain: bytes) -> bytes:
    """测试用的「加密」：加前缀再反转。DPAPI 在 CI 上不可用，替换实现即可。"""
    return b"FAKE:" + plain[::-1]


def _fake_unprotect(blob: bytes) -> bytes:
    if not blob.startswith(b"FAKE:"):
        raise OSError("解不开")
    return blob[len(b"FAKE:"):][::-1]


def _clear_boss_overrides(case: unittest.TestCase) -> None:
    """路径回退用例断言默认目录，必须摘掉 AGENTS.md 的隔离变量。"""
    patcher = mock.patch.dict(os.environ)
    patcher.start()
    case.addCleanup(patcher.stop)
    for name in ("BOSS_DATA_DIR", "BOSS_APPDATA_DIR"):
        os.environ.pop(name, None)


class StoreCase(unittest.TestCase):
    """把 secrets.dat 指到临时目录，加解密换成可逆的假实现。"""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = tmp.name
        self.path = os.path.join(self.dir, "secrets.dat")
        self._patch(secrets_store, "secrets_path", lambda: self.path)
        self._patch(secrets_store, "_protect", _fake_protect)
        self._patch(secrets_store, "_unprotect", _fake_unprotect)

    def _patch(self, obj, name, value):
        patcher = mock.patch.object(obj, name, value)
        patcher.start()
        self.addCleanup(patcher.stop)

    def _write_raw(self, blob: bytes):
        with open(self.path, "wb") as f:
            f.write(blob)


class TestRoundTrip(StoreCase):
    def test_roundtrip_plain_fields(self):
        data = {"provider": "deepseek", "base_url": "https://api.deepseek.com/v1",
                "api_key": "sk-abc123", "model": "deepseek-chat", "ack_privacy": True}
        secrets_store.save_secrets(data)
        self.assertEqual(secrets_store.load_secrets(), data)

    def test_roundtrip_chinese_and_special_chars(self):
        """密钥里什么字符都可能有：中文、引号、反斜杠、换行、emoji。"""
        key = '密钥-中文-!@#$%^&*()_+-=[]{}|;\':",.<>/?~`\n\t\\中文😀'
        data = {
            "provider": "智谱 · 中文服务商",
            "base_url": "https://example.com/v1/路径?q=1&x=\"y\"",
            "api_key": key,
            "model": "模型/名字 带空格",
            "ack_privacy": True,
        }
        secrets_store.save_secrets(data)
        loaded = secrets_store.load_secrets()
        self.assertEqual(loaded["api_key"], key)
        self.assertEqual(loaded, data)

    def test_saved_file_is_not_plaintext(self):
        secrets_store.save_secrets({"api_key": "sk-plain-should-not-leak"})
        with open(self.path, "rb") as f:
            raw = f.read()
        self.assertNotIn(b"sk-plain-should-not-leak", raw)
        self.assertTrue(raw.startswith(secrets_store._MAGIC))

    def test_missing_fields_are_normalized(self):
        secrets_store.save_secrets({"api_key": "sk-1"})
        loaded = secrets_store.load_secrets()
        self.assertEqual(loaded, {"provider": "", "base_url": "", "api_key": "sk-1",
                                  "model": "", "ack_privacy": False})

    def test_unknown_fields_are_dropped(self):
        secrets_store.save_secrets({"api_key": "sk-1", "临时字段": "别写进磁盘"})
        self.assertNotIn("临时字段", secrets_store.load_secrets())


class TestDegrade(StoreCase):
    """文件不存在 / 坏了 / 解不开都等于「没配」，一律返回 {}，不抛异常。"""

    def test_missing_file_returns_empty(self):
        self.assertEqual(secrets_store.load_secrets(), {})

    def test_garbage_file_returns_empty(self):
        self._write_raw(b"garbage\n")
        self.assertEqual(secrets_store.load_secrets(), {})
        self.assertIn("不是本模块写的文件", secrets_store.last_error())

    def test_corrupt_ciphertext_returns_empty(self):
        self._write_raw(secrets_store._MAGIC + b"this is not a valid blob")
        self.assertEqual(secrets_store.load_secrets(), {})
        self.assertIn("解不开", secrets_store.last_error())

    def test_broken_json_returns_empty(self):
        self._write_raw(secrets_store._MAGIC + _fake_protect(b"{not json"))
        self.assertEqual(secrets_store.load_secrets(), {})

    def test_non_dict_json_returns_empty(self):
        self._write_raw(secrets_store._MAGIC + _fake_protect(b"[1, 2, 3]"))
        self.assertEqual(secrets_store.load_secrets(), {})

    def test_empty_file_returns_empty(self):
        self._write_raw(b"")
        self.assertEqual(secrets_store.load_secrets(), {})

    def test_unreadable_file_returns_empty(self):
        with mock.patch("builtins.open", side_effect=PermissionError("拒绝访问")):
            self.assertEqual(secrets_store.load_secrets(), {})
        self.assertIn("读取", secrets_store.last_error())

    def test_last_error_clears_after_successful_load(self):
        self._write_raw(b"garbage\n")
        secrets_store.load_secrets()
        self.assertNotEqual(secrets_store.last_error(), "")
        secrets_store.save_secrets({"api_key": "sk-1"})
        secrets_store.load_secrets()
        self.assertEqual(secrets_store.last_error(), "")


class TestAtomicWrite(StoreCase):
    def test_save_creates_dir_and_leaves_no_temp_file(self):
        self.path = os.path.join(self.dir, "nested", "secrets.dat")
        secrets_store.save_secrets({"api_key": "sk-1"})
        self.assertEqual(os.listdir(os.path.dirname(self.path)), ["secrets.dat"])

    def test_failed_write_keeps_old_content_and_no_temp_file(self):
        secrets_store.save_secrets({"api_key": "sk-old"})
        with mock.patch.object(secrets_store, "_protect", side_effect=OSError("DPAPI 挂了")):
            with self.assertRaises(OSError):
                secrets_store.save_secrets({"api_key": "sk-new"})
        self.assertEqual(secrets_store.load_secrets()["api_key"], "sk-old")
        self.assertEqual(os.listdir(self.dir), ["secrets.dat"])


class TestUpdateAndClear(StoreCase):
    def test_update_keeps_untouched_fields(self):
        secrets_store.save_secrets({"base_url": "https://a/v1", "api_key": "sk-1",
                                    "model": "m1"})
        secrets_store.update_secrets({"model": "m2", "api_key": None})
        loaded = secrets_store.load_secrets()
        self.assertEqual(loaded["model"], "m2")
        self.assertEqual(loaded["api_key"], "sk-1")
        self.assertEqual(loaded["base_url"], "https://a/v1")

    def test_update_ignores_unknown_fields(self):
        secrets_store.update_secrets({"api_key": "sk-1", "乱七八糟": "x"})
        self.assertNotIn("乱七八糟", secrets_store.load_secrets())

    def test_clear_removes_file(self):
        secrets_store.save_secrets({"api_key": "sk-1"})
        self.assertTrue(os.path.exists(self.path))
        secrets_store.clear_secrets()
        self.assertFalse(os.path.exists(self.path))
        self.assertEqual(secrets_store.load_secrets(), {})

    def test_clear_on_missing_file_is_noop(self):
        secrets_store.clear_secrets()  # 不该抛异常


class TestSmtpSection(StoreCase):
    """smtp 段：往返、缺段时不给键、嵌套合并不抹掉 AI 凭据。"""

    def test_smtp_roundtrip_keeps_types(self):
        data = {"api_key": "sk-1", "smtp": {"host": "smtp.example.com", "port": 465,
                                            "user": "me@example.com", "password": "授权码",
                                            "use_tls": True, "sender_name": "张三"}}
        secrets_store.save_secrets(data)
        loaded = secrets_store.load_secrets()
        self.assertEqual(loaded["smtp"], data["smtp"])
        self.assertEqual(loaded["smtp"]["port"], 465)
        self.assertIs(loaded["smtp"]["use_tls"], True)

    def test_no_smtp_key_when_section_absent(self):
        secrets_store.save_secrets({"api_key": "sk-1"})
        self.assertNotIn("smtp", secrets_store.load_secrets())

    def test_unknown_smtp_fields_dropped(self):
        secrets_store.save_secrets({"smtp": {"host": "h", "乱七八糟": "x"}})
        self.assertNotIn("乱七八糟", secrets_store.load_secrets()["smtp"])

    def test_update_smtp_merges_without_wiping_ai_fields(self):
        secrets_store.save_secrets({"api_key": "sk-1", "model": "m1",
                                    "smtp": {"host": "h1", "user": "u1"}})
        secrets_store.update_secrets({"smtp": {"password": "p1"}})
        loaded = secrets_store.load_secrets()
        self.assertEqual(loaded["api_key"], "sk-1")
        self.assertEqual(loaded["model"], "m1")
        self.assertEqual(loaded["smtp"], {"host": "h1", "user": "u1", "password": "p1"})

    def test_update_smtp_skips_none(self):
        secrets_store.save_secrets({"smtp": {"host": "h1", "password": "p1"}})
        secrets_store.update_secrets({"smtp": {"host": None, "user": "u2"}})
        self.assertEqual(secrets_store.load_secrets()["smtp"],
                         {"host": "h1", "password": "p1", "user": "u2"})


class TestSecretsPath(unittest.TestCase):
    def setUp(self):
        _clear_boss_overrides(self)

    def test_uses_appdata_when_present(self):
        with mock.patch.dict(os.environ, {"APPDATA": r"C:\Users\someone\AppData\Roaming"}):
            self.assertEqual(secrets_store.secrets_path(),
                             os.path.join(r"C:\Users\someone\AppData\Roaming",
                                          "yunsun", "secrets.dat"))

    def test_falls_back_to_home_config_without_appdata(self):
        env = {k: v for k, v in os.environ.items()
               if k not in ("APPDATA", "BOSS_DATA_DIR", "BOSS_APPDATA_DIR")}
        with mock.patch.dict(os.environ, env, clear=True):
            path = secrets_store.secrets_path()
        self.assertEqual(path, os.path.join(os.path.expanduser("~"), ".config",
                                            "yunsun", "secrets.dat"))

    def test_empty_appdata_falls_back(self):
        with mock.patch.dict(os.environ, {"APPDATA": "   "}):
            self.assertIn(os.path.join(".config", "yunsun"), secrets_store.secrets_path())


@unittest.skipUnless(sys.platform == "win32", "DPAPI 只在 Windows 上有")
class TestRealDpapi(StoreCase):
    """真跑一次 DPAPI：证明 ctypes 的结构体和参数没错，中文也能原样回来。"""

    def setUp(self):
        super().setUp()
        # 撤掉假的加解密，换回真的 crypt32
        self._patch(secrets_store, "_protect", _ORIGINAL_PROTECT)
        self._patch(secrets_store, "_unprotect", _ORIGINAL_UNPROTECT)

    def test_real_dpapi_roundtrip(self):
        key = "sk-中文密钥-!@#$%^&*()_+\\|;:'\",.<>/?~"
        secrets_store.save_secrets({"provider": "本地", "base_url": "http://127.0.0.1:1/v1",
                                    "api_key": key, "model": "中文模型", "ack_privacy": True})
        loaded = secrets_store.load_secrets()
        self.assertEqual(loaded["api_key"], key)
        self.assertEqual(loaded["model"], "中文模型")
        self.assertEqual(secrets_store.last_error(), "")

    def test_real_dpapi_rejects_foreign_blob(self):
        self._write_raw(secrets_store._MAGIC + b"\x00" * 64)
        self.assertEqual(secrets_store.load_secrets(), {})
        self.assertIn("解不开", secrets_store.last_error())


class TestStdlibOnly(unittest.TestCase):
    def test_module_imports_only_stdlib_and_app_paths(self):
        """这层不许依赖 requests / src.ai / server；src.app_paths 是纯标准库叶子。"""
        import ast
        with open(secrets_store.__file__, "r", encoding="utf-8") as f:
            source = f.read()
        names = set()
        for node in ast.walk(ast.parse(source)):
            if isinstance(node, ast.Import):
                names.update(alias.name for alias in node.names)
            elif isinstance(node, ast.ImportFrom) and node.module:
                names.add(node.module)
        self.assertLessEqual(names, {"ctypes", "json", "os", "sys", "tempfile",
                                     "src.app_paths"})


if __name__ == "__main__":
    unittest.main()
