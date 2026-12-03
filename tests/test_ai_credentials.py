"""AI 凭据三层解析：环境变量 > secrets.dat > config.yaml，整层取一。不联网。"""
import os
import tempfile
import unittest
from unittest import mock

from src import config
from src.utils import secrets_store

# load_ai_config 在本次改动前就有的字段，一个都不许少（调用方靠它们）
_LEGACY_FIELDS = (
    "enabled", "base_url", "api_key", "model", "timeout", "temperature",
    "concurrency", "resume_path", "resumes", "default_resume", "min_score",
    "daily_limit", "max_inactive_days", "fill_gap_min", "fill_gap_max",
    "fill_settle", "auto_after_collect",
)

_FILE_AI = {
    "enabled": True,
    "base_url": "http://127.0.0.1:3425/v1",
    "api_key": "file-key",
    "model": "file-model",
    "timeout": 45,
    "concurrency": 2,
    "min_score": 70,
}
_SECRETS = {"provider": "deepseek", "base_url": "https://api.deepseek.com/v1",
            "api_key": "secrets-key", "model": "secrets-model", "ack_privacy": True}
_ENV = {"BOSS_AI_BASE_URL": "https://env.example/v1", "BOSS_AI_API_KEY": "env-key",
        "BOSS_AI_MODEL": "env-model"}


def _load(raw=None, secrets=None, env=None):
    """三层都换成测试值后跑 load_ai_config（顺便清掉机器上真有的 BOSS_AI_*）。"""
    clean_env = {k: v for k, v in os.environ.items() if not k.startswith("BOSS_AI_")}
    clean_env.update(env or {})
    with mock.patch.object(config, "_read_yaml", lambda: {"ai": raw or {}}), \
         mock.patch.object(secrets_store, "load_secrets", lambda: dict(secrets or {})), \
         mock.patch.dict(os.environ, clean_env, clear=True):
        return config.load_ai_config()


class TestPriority(unittest.TestCase):
    def test_env_wins_over_secrets_and_file(self):
        cfg = _load(raw=_FILE_AI, secrets=_SECRETS, env=_ENV)
        self.assertEqual(cfg["source"], "env")
        self.assertEqual(cfg["base_url"], "https://env.example/v1")
        self.assertEqual(cfg["api_key"], "env-key")
        self.assertEqual(cfg["model"], "env-model")

    def test_secrets_wins_over_file(self):
        cfg = _load(raw=_FILE_AI, secrets=_SECRETS)
        self.assertEqual(cfg["source"], "secrets")
        self.assertEqual(cfg["base_url"], "https://api.deepseek.com/v1")
        self.assertEqual(cfg["api_key"], "secrets-key")
        self.assertEqual(cfg["model"], "secrets-model")
        self.assertEqual(cfg["provider"], "deepseek")
        self.assertTrue(cfg["ack_privacy"])

    def test_file_used_when_upper_layers_absent(self):
        cfg = _load(raw=_FILE_AI)
        self.assertEqual(cfg["source"], "file")
        self.assertEqual(cfg["base_url"], "http://127.0.0.1:3425/v1")
        self.assertEqual(cfg["api_key"], "file-key")
        self.assertEqual(cfg["model"], "file-model")

    def test_none_when_all_layers_empty(self):
        cfg = _load()
        self.assertEqual(cfg["source"], "none")
        self.assertEqual(cfg["base_url"], "")
        self.assertEqual(cfg["api_key"], "")
        self.assertEqual(cfg["model"], "")
        self.assertEqual(cfg["provider"], "")
        self.assertFalse(cfg["ack_privacy"])

    def test_model_only_secrets_still_counts_as_a_layer(self):
        cfg = _load(raw=_FILE_AI, secrets={"model": "only-model"})
        self.assertEqual(cfg["source"], "secrets")
        self.assertEqual(cfg["model"], "only-model")


class TestWholeLayer(unittest.TestCase):
    """整层取一：命中哪层就整层用它的三项，不跨层拼装。"""

    def test_env_layer_does_not_borrow_from_file(self):
        cfg = _load(raw=_FILE_AI, env={"BOSS_AI_BASE_URL": "https://env.example/v1"})
        self.assertEqual(cfg["source"], "env")
        self.assertEqual(cfg["base_url"], "https://env.example/v1")
        self.assertEqual(cfg["api_key"], "", "不能把 config.yaml 的 key 拼到环境变量的地址上")
        self.assertEqual(cfg["model"], "")

    def test_secrets_layer_does_not_borrow_from_file(self):
        cfg = _load(raw=_FILE_AI, secrets={"base_url": "https://api.deepseek.com/v1"})
        self.assertEqual(cfg["source"], "secrets")
        self.assertEqual(cfg["base_url"], "https://api.deepseek.com/v1")
        self.assertEqual(cfg["api_key"], "", "不能把 config.yaml 的 key 拼到加密存储的地址上")
        self.assertEqual(cfg["model"], "")

    def test_file_layer_allows_base_url_without_key(self):
        """本地 Ollama 这类服务不需要 key，只有 base_url 也算配好了。"""
        cfg = _load(raw={"base_url": "http://127.0.0.1:11434/v1", "model": "qwen2.5"})
        self.assertEqual(cfg["source"], "file")
        self.assertEqual(cfg["base_url"], "http://127.0.0.1:11434/v1")
        self.assertEqual(cfg["api_key"], "")


class TestReturnedShape(unittest.TestCase):
    def test_legacy_fields_are_all_preserved(self):
        cfg = _load(raw=_FILE_AI, secrets=_SECRETS)
        for key in _LEGACY_FIELDS:
            self.assertIn(key, cfg, f"字段 {key} 被删了，现有调用方会 KeyError")

    def test_non_credential_fields_come_from_yaml_regardless_of_source(self):
        cfg = _load(raw=_FILE_AI, secrets=_SECRETS)
        self.assertEqual(cfg["source"], "secrets")
        self.assertEqual(cfg["timeout"], 45.0)
        self.assertEqual(cfg["concurrency"], 2)
        self.assertEqual(cfg["min_score"], 70)
        self.assertTrue(cfg["enabled"])

    def test_ack_privacy_defaults_false_for_env_and_file(self):
        self.assertFalse(_load(raw=_FILE_AI, env=_ENV)["ack_privacy"])
        self.assertFalse(_load(raw=_FILE_AI)["ack_privacy"])
        self.assertTrue(_load(raw=_FILE_AI, secrets=_SECRETS)["ack_privacy"])

    def test_values_are_stripped(self):
        cfg = _load(raw={"base_url": "  http://127.0.0.1:11434/v1  ", "model": " qwen "})
        self.assertEqual(cfg["base_url"], "http://127.0.0.1:11434/v1")
        self.assertEqual(cfg["model"], "qwen")


class TestBrokenSecretsFallsBack(unittest.TestCase):
    """坏掉的 secrets.dat 必须静默降级到 config.yaml，不能抛异常。"""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = os.path.join(tmp.name, "secrets.dat")
        patcher = mock.patch.object(secrets_store, "secrets_path", lambda: self.path)
        patcher.start()
        self.addCleanup(patcher.stop)

    def _load_with_real_store(self):
        clean_env = {k: v for k, v in os.environ.items() if not k.startswith("BOSS_AI_")}
        with mock.patch.object(config, "_read_yaml", lambda: {"ai": _FILE_AI}), \
             mock.patch.dict(os.environ, clean_env, clear=True):
            return config.load_ai_config()

    def test_garbage_file_falls_back_to_file(self):
        with open(self.path, "wb") as f:
            f.write(b"garbage\n")
        cfg = self._load_with_real_store()
        self.assertEqual(cfg["source"], "file")
        self.assertEqual(cfg["api_key"], "file-key")

    def test_empty_file_falls_back_to_file(self):
        open(self.path, "wb").close()
        self.assertEqual(self._load_with_real_store()["source"], "file")

    def test_no_file_falls_back_to_file(self):
        self.assertEqual(self._load_with_real_store()["source"], "file")

    def test_good_file_is_used(self):
        """同一套真存取：写进去就应该被认成 secrets 层。"""
        with mock.patch.object(secrets_store, "_protect", lambda p: b"FAKE:" + p[::-1]), \
             mock.patch.object(secrets_store, "_unprotect",
                               lambda b: b[len(b"FAKE:"):][::-1]):
            secrets_store.save_secrets({"base_url": "https://api.deepseek.com/v1",
                                        "api_key": "sk-real", "model": "deepseek-chat"})
            cfg = self._load_with_real_store()
        self.assertEqual(cfg["source"], "secrets")
        self.assertEqual(cfg["api_key"], "sk-real")


class TestResolveFunction(unittest.TestCase):
    def test_returns_layer_and_source(self):
        with mock.patch.object(config, "_read_yaml", lambda: {"ai": _FILE_AI}):
            layer, source = config.resolve_ai_credentials(_FILE_AI)
        self.assertEqual(source, "file")
        self.assertEqual(set(layer), {"provider", "base_url", "api_key", "model", "ack_privacy"})

    def test_tolerates_non_dict_raw(self):
        clean_env = {k: v for k, v in os.environ.items() if not k.startswith("BOSS_AI_")}
        with mock.patch.object(secrets_store, "load_secrets", lambda: {}), \
             mock.patch.dict(os.environ, clean_env, clear=True):
            layer, source = config.resolve_ai_credentials("这不是 dict")
        self.assertEqual(source, "none")
        self.assertEqual(layer["base_url"], "")


if __name__ == "__main__":
    unittest.main()
