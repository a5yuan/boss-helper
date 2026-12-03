"""AI 配置的四个后端端点：读配置 / 写配置 / 测试连接 / 拉模型列表。

全部离线：``secrets.dat`` 换成内存实现（不碰 DPAPI 和真实 %APPDATA%），
``requests`` 换成 mock（不发一个真实请求）。
"""
import json
import unittest
from unittest import mock

import requests

from server import app as server_app
from src import config
from src.utils import secrets_store

_FAKE_PATH = "C:/fake/boss-helper/secrets.dat"

# 假 key：形状像真的，方便断言「响应里 grep 不到它」
_FAKE_KEY = "sk-fake-do-not-leak-9f8e7d"

_STORED = {"provider": "deepseek", "base_url": "https://api.deepseek.com/v1",
           "api_key": _FAKE_KEY, "model": "deepseek-chat", "ack_privacy": True}


class _MemoryStore:
    """``secrets.dat`` 的内存替身。"""

    def __init__(self, data=None):
        self.data = dict(data or {})

    def load(self):
        return dict(self.data)

    def update(self, changes):
        for key, value in (changes or {}).items():
            if key in secrets_store.SECRET_FIELDS and value is not None:
                self.data[key] = value
        return {k: self.data.get(k) for k in secrets_store.SECRET_FIELDS}

    def save(self, data):
        self.data = dict(data or {})

    def clear(self):
        self.data = {}


def _cfg_from_store(store):
    """模拟 ``load_ai_config()``：只描述 secrets 层（够用，且会跟着写入变）。"""
    def _load():
        data = store.data
        keyed = any(data.get(k) for k in ("base_url", "api_key", "model"))
        return {
            "provider": data.get("provider", ""),
            "base_url": data.get("base_url", ""),
            "api_key": data.get("api_key", ""),
            "model": data.get("model", ""),
            "ack_privacy": bool(data.get("ack_privacy", False)),
            "source": "secrets" if keyed else "none",
        }
    return _load


class _AiEnv:
    """把加密存储和配置读取换成内存实现，退出时还原。"""

    def __init__(self, data=None):
        self.store = _MemoryStore(data)
        self._patchers = []

    def __enter__(self):
        self._patchers = [
            mock.patch.multiple(
                secrets_store,
                load_secrets=self.store.load,
                update_secrets=self.store.update,
                save_secrets=self.store.save,
                clear_secrets=self.store.clear,
                secrets_path=lambda: _FAKE_PATH,
            ),
            mock.patch.object(config, "load_ai_config", _cfg_from_store(self.store)),
        ]
        for patcher in self._patchers:
            patcher.start()
        return self.store

    def __exit__(self, *exc_info):
        for patcher in reversed(self._patchers):
            patcher.stop()
        return False


def _body(**kwargs):
    return server_app.AiConfigBody(**kwargs)


def _json(resp):
    return json.loads(resp.body.decode("utf-8"))


def _fake_response(status=200, payload=None, text=""):
    resp = mock.Mock()
    resp.status_code = status
    resp.text = text or json.dumps(payload or {})
    resp.json.return_value = payload if payload is not None else {}
    return resp


class TestGetConfig(unittest.TestCase):
    def test_never_returns_the_key_itself(self):
        """硬要求：响应里 grep 不到 key 的任何片段。"""
        with _AiEnv(_STORED):
            result = server_app.api_ai_config()
        dump = json.dumps(result, ensure_ascii=False)
        self.assertNotIn(_FAKE_KEY, dump)
        self.assertNotIn("sk-fake-do-not-leak", dump)
        self.assertNotIn("api_key", result)
        self.assertTrue(result["has_key"])

    def test_response_shape_is_the_documented_seven_fields(self):
        with _AiEnv(_STORED):
            result = server_app.api_ai_config()
        self.assertEqual(set(result), {"provider", "base_url", "model", "has_key",
                                       "source", "ack_privacy", "secrets_path"})
        self.assertEqual(result["base_url"], "https://api.deepseek.com/v1")
        self.assertEqual(result["model"], "deepseek-chat")
        self.assertEqual(result["provider"], "deepseek")
        self.assertEqual(result["source"], "secrets")
        self.assertTrue(result["ack_privacy"])
        self.assertEqual(result["secrets_path"], _FAKE_PATH)

    def test_has_key_false_when_base_url_only(self):
        """本地 Ollama 这类不需要 key 的服务：有地址但 has_key 为假。"""
        with _AiEnv({"base_url": "http://127.0.0.1:11434/v1", "model": "qwen2.5"}):
            result = server_app.api_ai_config()
        self.assertFalse(result["has_key"])
        self.assertEqual(result["source"], "secrets")

    def test_source_none_when_nothing_configured(self):
        with _AiEnv():
            result = server_app.api_ai_config()
        self.assertEqual(result["source"], "none")
        self.assertEqual(result["base_url"], "")
        self.assertFalse(result["has_key"])
        self.assertFalse(result["ack_privacy"])


class TestSaveConfig(unittest.TestCase):
    def test_empty_api_key_means_keep_not_clear(self):
        with _AiEnv(_STORED) as store:
            result = server_app.api_ai_config_save(_body(api_key="", model="deepseek-reasoner"))
            self.assertTrue(result["ok"])
            self.assertEqual(store.data["api_key"], _FAKE_KEY)
            self.assertEqual(store.data["model"], "deepseek-reasoner")
            # 再 GET 一次确认界面看到的还是「已配置」
            self.assertTrue(server_app.api_ai_config()["has_key"])

    def test_missing_api_key_also_keeps_existing(self):
        with _AiEnv(_STORED) as store:
            server_app.api_ai_config_save(_body(base_url="https://api.deepseek.com/v1"))
            self.assertEqual(store.data["api_key"], _FAKE_KEY)

    def test_clear_key_flag_is_the_only_way_to_clear(self):
        with _AiEnv(_STORED) as store:
            result = server_app.api_ai_config_save(_body(clear_key=True))
            self.assertTrue(result["ok"])
            self.assertEqual(store.data["api_key"], "")
            self.assertFalse(server_app.api_ai_config()["has_key"])

    def test_new_key_overrides_stored_one(self):
        with _AiEnv(_STORED) as store:
            server_app.api_ai_config_save(_body(api_key="  sk-brand-new  "))
            self.assertEqual(store.data["api_key"], "sk-brand-new")

    def test_ack_privacy_missing_is_rejected_with_400(self):
        with _AiEnv() as store:
            resp = server_app.api_ai_config_save(
                _body(base_url="https://api.deepseek.com/v1", model="m", api_key="k"))
            self.assertEqual(resp.status_code, 400)
            self.assertEqual(_json(resp), {"ok": False, "error": "请先确认隐私说明"})
            # 被拒时一个字段都不许落盘
            self.assertEqual(store.data, {})

    def test_ack_privacy_false_is_rejected_with_400(self):
        with _AiEnv() as store:
            resp = server_app.api_ai_config_save(_body(ack_privacy=False))
            self.assertEqual(resp.status_code, 400)
            self.assertEqual(store.data, {})

    def test_ack_privacy_confirmed_before_allows_saving(self):
        """隐私说明只需要确认一次，后续保存不必每回都勾。"""
        with _AiEnv(_STORED) as store:
            result = server_app.api_ai_config_save(_body(ack_privacy=False, model="another"))
            self.assertTrue(result["ok"])
            self.assertEqual(store.data["model"], "another")
            self.assertTrue(store.data["ack_privacy"])

    def test_ack_privacy_true_is_persisted(self):
        with _AiEnv() as store:
            result = server_app.api_ai_config_save(
                _body(ack_privacy=True, base_url="https://api.deepseek.com/v1",
                      api_key="sk-1", model="deepseek-chat"))
            self.assertTrue(result["ok"])
            self.assertEqual(result, {"ok": True, "source": "secrets"})
            self.assertTrue(store.data["ack_privacy"])

    def test_base_url_loses_chat_completions_suffix_and_slashes(self):
        with _AiEnv({"ack_privacy": True}) as store:
            server_app.api_ai_config_save(
                _body(base_url="  https://api.deepseek.com/v1/chat/completions/  "))
            self.assertEqual(store.data["base_url"], "https://api.deepseek.com/v1")

    def test_base_url_trailing_slashes_are_trimmed(self):
        with _AiEnv({"ack_privacy": True}) as store:
            server_app.api_ai_config_save(_body(base_url="https://x.example/v1///"))
            self.assertEqual(store.data["base_url"], "https://x.example/v1")

    def test_provider_and_model_are_saved(self):
        with _AiEnv({"ack_privacy": True}) as store:
            server_app.api_ai_config_save(
                _body(provider=" zhipu ", base_url="https://open.bigmodel.cn/api/paas/v4",
                      model=" glm-4-plus "))
            self.assertEqual(store.data["provider"], "zhipu")
            self.assertEqual(store.data["model"], "glm-4-plus")
            self.assertEqual(store.data["base_url"], "https://open.bigmodel.cn/api/paas/v4")


class TestTestConnection(unittest.TestCase):
    def test_success_reports_latency_and_sends_one_token_chat(self):
        with _AiEnv(_STORED), \
             mock.patch.object(server_app.requests, "post",
                               return_value=_fake_response(200, {"choices": []})) as post:
            result = server_app.api_ai_test(_body())
        self.assertTrue(result["ok"])
        self.assertEqual(result["model"], "deepseek-chat")
        self.assertIsInstance(result["latency_ms"], int)
        self.assertGreaterEqual(result["latency_ms"], 0)

        args, kwargs = post.call_args
        self.assertEqual(args[0], "https://api.deepseek.com/v1/chat/completions")
        self.assertEqual(kwargs["json"]["max_tokens"], 1)
        self.assertEqual(kwargs["json"]["messages"], [{"role": "user", "content": "hi"}])
        self.assertEqual(kwargs["headers"]["Authorization"], f"Bearer {_FAKE_KEY}")

    def test_timeout_is_capped_at_15_seconds(self):
        with _AiEnv(_STORED), \
             mock.patch.object(server_app.requests, "post",
                               return_value=_fake_response(200, {})) as post:
            server_app.api_ai_test(_body())
        self.assertEqual(post.call_args.kwargs["timeout"], 15)

    def test_401_is_reported_as_auth_not_500(self):
        with _AiEnv(_STORED), \
             mock.patch.object(server_app.requests, "post",
                               return_value=_fake_response(401, text="unauthorized")):
            result = server_app.api_ai_test(_body())
        self.assertEqual(result, {"ok": False, "error_type": "auth", "error": "密钥无效"})

    def test_403_is_reported_as_auth(self):
        with _AiEnv(_STORED), \
             mock.patch.object(server_app.requests, "post",
                               return_value=_fake_response(403, text="forbidden")):
            result = server_app.api_ai_test(_body())
        self.assertFalse(result["ok"])
        self.assertEqual(result["error_type"], "auth")

    def test_connection_error_is_reported_as_network(self):
        with _AiEnv(_STORED), \
             mock.patch.object(server_app.requests, "post",
                               side_effect=requests.ConnectionError("boom")):
            result = server_app.api_ai_test(_body())
        self.assertFalse(result["ok"])
        self.assertEqual(result["error_type"], "network")

    def test_timeout_is_reported_as_network(self):
        with _AiEnv(_STORED), \
             mock.patch.object(server_app.requests, "post",
                               side_effect=requests.Timeout("slow")):
            result = server_app.api_ai_test(_body())
        self.assertFalse(result["ok"])
        self.assertEqual(result["error_type"], "network")

    def test_body_overrides_current_config(self):
        with _AiEnv(_STORED), \
             mock.patch.object(server_app.requests, "post",
                               return_value=_fake_response(200, {})) as post:
            result = server_app.api_ai_test(
                _body(base_url="https://other.example/v1/chat/completions",
                      api_key="sk-typed", model="other-model"))
        self.assertEqual(result["model"], "other-model")
        args, kwargs = post.call_args
        self.assertEqual(args[0], "https://other.example/v1/chat/completions")
        self.assertEqual(kwargs["headers"]["Authorization"], "Bearer sk-typed")

    def test_no_base_url_is_a_config_error_without_network_call(self):
        with _AiEnv(), mock.patch.object(server_app.requests, "post") as post:
            result = server_app.api_ai_test()
        self.assertFalse(result["ok"])
        self.assertEqual(result["error_type"], "config")
        post.assert_not_called()

    def test_404_mentions_model_and_base_url(self):
        with _AiEnv(_STORED), \
             mock.patch.object(server_app.requests, "post",
                               return_value=_fake_response(404, text="not found")):
            result = server_app.api_ai_test(_body())
        self.assertFalse(result["ok"])
        self.assertEqual(result["error_type"], "http")
        self.assertIn("deepseek-chat", result["error"])
        self.assertIn("https://api.deepseek.com/v1", result["error"])


class TestModels(unittest.TestCase):
    def test_models_come_back_alphabetically(self):
        payload = {"object": "list", "data": [{"id": "zeta"}, {"id": "alpha"},
                                              {"id": "mid"}]}
        with _AiEnv(_STORED), \
             mock.patch.object(server_app.requests, "get",
                               return_value=_fake_response(200, payload)) as get:
            result = server_app.api_ai_models()
        self.assertTrue(result["ok"])
        self.assertEqual(result["models"], ["alpha", "mid", "zeta"])
        self.assertEqual(get.call_args.args[0], "https://api.deepseek.com/v1/models")
        self.assertEqual(get.call_args.kwargs["headers"]["Authorization"],
                         f"Bearer {_FAKE_KEY}")

    def test_plain_array_and_string_rows_are_accepted(self):
        payload = [{"id": "b"}, "a"]
        with _AiEnv(_STORED), \
             mock.patch.object(server_app.requests, "get",
                               return_value=_fake_response(200, payload)):
            result = server_app.api_ai_models()
        self.assertEqual(result["models"], ["a", "b"])

    def test_http_error_returns_empty_list_not_500(self):
        with _AiEnv(_STORED), \
             mock.patch.object(server_app.requests, "get",
                               return_value=_fake_response(404, text="not found")):
            result = server_app.api_ai_models()
        self.assertEqual(result, {"ok": False, "models": [],
                                  "error": "该服务商不提供模型列表"})

    def test_unparsable_body_returns_empty_list(self):
        broken = mock.Mock(status_code=200)
        broken.json.side_effect = ValueError("not json")
        with _AiEnv(_STORED), mock.patch.object(server_app.requests, "get",
                                                return_value=broken):
            result = server_app.api_ai_models()
        self.assertFalse(result["ok"])
        self.assertEqual(result["models"], [])

    def test_unknown_shape_returns_empty_list(self):
        with _AiEnv(_STORED), \
             mock.patch.object(server_app.requests, "get",
                               return_value=_fake_response(200, {"ok": 1})):
            result = server_app.api_ai_models()
        self.assertEqual(result["models"], [])
        self.assertFalse(result["ok"])

    def test_network_error_returns_empty_list(self):
        with _AiEnv(_STORED), \
             mock.patch.object(server_app.requests, "get",
                               side_effect=requests.ConnectionError("boom")):
            result = server_app.api_ai_models()
        self.assertFalse(result["ok"])
        self.assertEqual(result["models"], [])

    def test_no_base_url_returns_empty_list(self):
        with _AiEnv(), mock.patch.object(server_app.requests, "get") as get:
            result = server_app.api_ai_models()
        self.assertFalse(result["ok"])
        self.assertEqual(result["models"], [])
        get.assert_not_called()

    def test_base_url_query_override_is_normalized(self):
        with _AiEnv(_STORED), \
             mock.patch.object(server_app.requests, "get",
                               return_value=_fake_response(200, {"data": [{"id": "m"}]})) as get:
            result = server_app.api_ai_models(base_url="https://proxy.example/v1/chat/completions")
        self.assertTrue(result["ok"])
        self.assertEqual(get.call_args.args[0], "https://proxy.example/v1/models")


if __name__ == "__main__":
    unittest.main()
