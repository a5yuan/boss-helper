"""更新接口：/api/update/check / apply / status。不联网、不退出测试进程。"""
import time
import unittest
from unittest import mock

import server.app as server_app


def _info(**overrides):
    info = {
        "ok": True,
        "has_update": True,
        "current_version": "0.2.2",
        "latest_version": "0.2.3",
        "download_url": "https://dl/pkg.zip",
        "sha256": "a" * 64,
        "notes": "notes",
        "error": "",
    }
    info.update(overrides)
    return info


class _Base(unittest.TestCase):
    def setUp(self):
        server_app._update_state.update(running=False, stage="idle", done=0,
                                        total=0, version="", error="")
        self.addCleanup(server_app._update_state.update, running=False,
                        stage="idle", done=0, total=0, version="", error="")

    def _wait_idle(self, timeout=5.0):
        deadline = time.time() + timeout
        while time.time() < deadline:
            if server_app._update_state["stage"] in ("restarting", "error"):
                return
            time.sleep(0.01)
        self.fail(f"更新线程没有结束：{server_app._update_state}")


class TestCheck(_Base):
    def test_returns_module_result(self):
        fake = _info()
        with mock.patch.object(server_app, "check_latest", return_value=fake) as check:
            resp = server_app.api_update_check()

        self.assertIs(resp, fake)
        check.assert_called_once()
        repo, version = check.call_args.args
        self.assertEqual(repo, server_app.UPDATE_REPO)
        self.assertEqual(version, server_app.__version__)


class TestApply(_Base):
    def test_source_mode_is_rejected(self):
        with mock.patch.object(server_app, "_update_supported",
                               return_value=(False, "源码模式不支持自动更新，请使用打包版")):
            resp = server_app.api_update_apply()

        self.assertFalse(resp["ok"])
        self.assertIn("源码模式", resp["error"])

    def test_running_update_is_rejected(self):
        server_app._update_state["running"] = True
        with mock.patch.object(server_app, "_update_supported", return_value=(True, "")):
            resp = server_app.api_update_apply()

        self.assertFalse(resp["ok"])
        self.assertEqual(resp["error"], "更新已在运行")

    def test_collection_running_is_rejected(self):
        with mock.patch.object(server_app, "_update_supported", return_value=(True, "")), \
             mock.patch.object(type(server_app.session), "running",
                               new_callable=mock.PropertyMock, return_value=True):
            resp = server_app.api_update_apply()

        self.assertFalse(resp["ok"])
        self.assertIn("任务运行中", resp["error"])

    def test_happy_path_spawns_updater_and_restarts(self):
        popen = mock.Mock()
        with mock.patch.object(server_app, "_update_supported", return_value=(True, "")), \
             mock.patch.object(server_app, "check_latest", return_value=_info()), \
             mock.patch.object(server_app, "download") as download, \
             mock.patch.object(server_app, "apply_update",
                               return_value=r"C:\tmp\updater.bat") as apply, \
             mock.patch.object(server_app.subprocess, "Popen", popen), \
             mock.patch.object(server_app.app_paths, "exe_dir",
                               return_value=r"C:\apps\BOSS"), \
             mock.patch.object(server_app.os, "_exit") as exit_mock, \
             mock.patch.object(server_app, "_UPDATE_RESTART_DELAY", 0):
            resp = server_app.api_update_apply()
            self.assertTrue(resp["ok"])
            self._wait_idle()

        self.assertEqual(download.call_args.args[0], "https://dl/pkg.zip")
        self.assertEqual(download.call_args.args[2], "a" * 64)
        self.assertEqual(apply.call_args.args[1], r"C:\apps\BOSS")
        self.assertEqual(apply.call_args.kwargs["process_id"], server_app.os.getpid())
        popen.assert_called_once()
        self.assertEqual(popen.call_args.args[0][:2], ["cmd", "/c"])
        self.assertEqual(server_app._update_state["stage"], "restarting")
        self.assertEqual(server_app._update_state["version"], "0.2.3")
        self.assertFalse(server_app._update_state["running"])
        exit_mock.assert_called_once_with(0)

    def test_no_update_sets_error_without_spawning(self):
        popen = mock.Mock()
        with mock.patch.object(server_app, "_update_supported", return_value=(True, "")), \
             mock.patch.object(server_app, "check_latest",
                               return_value=_info(has_update=False, error="还没有发布过版本")), \
             mock.patch.object(server_app.subprocess, "Popen", popen), \
             mock.patch.object(server_app.os, "_exit"):
            server_app.api_update_apply()
            self._wait_idle()

        self.assertEqual(server_app._update_state["stage"], "error")
        self.assertIn("还没有发布过版本", server_app._update_state["error"])
        popen.assert_not_called()

    def test_missing_sha_stops_before_download(self):
        with mock.patch.object(server_app, "_update_supported", return_value=(True, "")), \
             mock.patch.object(server_app, "check_latest",
                               return_value=_info(sha256="")), \
             mock.patch.object(server_app, "download") as download, \
             mock.patch.object(server_app.os, "_exit"):
            server_app.api_update_apply()
            self._wait_idle()

        download.assert_not_called()
        self.assertEqual(server_app._update_state["stage"], "error")
        self.assertIn("SHA256", server_app._update_state["error"])

    def test_status_shape(self):
        self.assertEqual(
            set(server_app.api_update_status()),
            {"running", "stage", "done", "total", "version", "error"},
        )


if __name__ == "__main__":
    unittest.main()
