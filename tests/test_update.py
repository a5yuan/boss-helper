"""一键自动更新纯逻辑：检测 / 下载 / 校验 / 换包脚本。

全部用注入的假 HTTP 响应，不打真网（CI 无外网也能跑）。
"""
import glob
import hashlib
import os
import tempfile
import unittest
import zipfile

from src import update

API_URL = update.RELEASES_API.format(repo=update.DEFAULT_REPO)


class FakeResponse:
    def __init__(self, status_code=200, payload=None, text="", content=b"",
                 headers=None):
        self.status_code = status_code
        self._payload = payload
        self.text = text
        self._content = content
        self.headers = headers or {}

    def json(self):
        if isinstance(self._payload, Exception):
            raise self._payload
        return self._payload

    def iter_content(self, chunk_size=1024):
        for start in range(0, len(self._content), chunk_size):
            yield self._content[start:start + chunk_size]


class FakeGet:
    """按 URL 查表；值是异常就抛出，用来模拟网络失败。"""

    def __init__(self, responses):
        self.responses = responses
        self.calls = []

    def __call__(self, url, timeout=5, stream=False):
        self.calls.append((url, stream))
        value = self.responses.get(url)
        if isinstance(value, BaseException):
            raise value
        return value


def _asset(name, url, digest=""):
    return {"name": name, "browser_download_url": url, "digest": digest}


def _release(tag, assets, body="修复若干问题"):
    return {"tag_name": tag, "body": body, "assets": assets}


def _zip_bytes(files: dict[str, bytes]) -> bytes:
    import io

    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as zf:
        for name, content in files.items():
            zf.writestr(name, content)
    return buffer.getvalue()


class TestCheckLatest(unittest.TestCase):
    def test_has_update_reads_sha_from_asset(self):
        content = b"fake-zip-payload"
        digest = hashlib.sha256(content).hexdigest()
        get = FakeGet({
            API_URL: FakeResponse(payload=_release("v0.2.3", [
                _asset("BOSS直聘助手-v0.2.3.zip", "https://dl/pkg.zip"),
                _asset("sha256.txt", "https://dl/sha256.txt"),
            ])),
            "https://dl/sha256.txt": FakeResponse(
                text=f"{digest}  BOSS直聘助手-v0.2.3.zip\n"),
        })

        info = update.check_latest("a5yuan/boss-helper", "0.2.2", http_get=get)

        self.assertTrue(info["ok"])
        self.assertTrue(info["has_update"])
        self.assertEqual(info["latest_version"], "0.2.3")
        self.assertEqual(info["download_url"], "https://dl/pkg.zip")
        self.assertEqual(info["sha256"], digest)
        self.assertEqual(info["notes"], "修复若干问题")
        self.assertEqual(info["error"], "")

    def test_sha_falls_back_to_asset_digest(self):
        digest = hashlib.sha256(b"x").hexdigest()
        get = FakeGet({API_URL: FakeResponse(payload=_release("v0.2.3", [
            _asset("pkg.zip", "https://dl/pkg.zip", digest="sha256:" + digest),
        ]))})

        info = update.check_latest("a5yuan/boss-helper", "0.2.2", http_get=get)

        self.assertTrue(info["has_update"])
        self.assertEqual(info["sha256"], digest)

    def test_missing_sha_keeps_update_but_disables_auto_install(self):
        get = FakeGet({API_URL: FakeResponse(payload=_release("v0.2.3", [
            _asset("pkg.zip", "https://dl/pkg.zip"),
        ]))})

        info = update.check_latest("a5yuan/boss-helper", "0.2.2", http_get=get)

        self.assertTrue(info["has_update"])
        self.assertEqual(info["sha256"], "")
        self.assertIn("sha256.txt", info["error"])

    def test_same_version_is_not_an_update(self):
        get = FakeGet({API_URL: FakeResponse(payload=_release("v0.2.2", [
            _asset("pkg.zip", "https://dl/pkg.zip"),
        ]))})

        info = update.check_latest("a5yuan/boss-helper", "0.2.2", http_get=get)

        self.assertTrue(info["ok"])
        self.assertFalse(info["has_update"])
        self.assertEqual(info["error"], "")

    def test_version_padding(self):
        get = FakeGet({API_URL: FakeResponse(payload=_release("v0.3", [
            _asset("pkg.zip", "https://dl/pkg.zip"),
        ]))})

        info = update.check_latest("a5yuan/boss-helper", "0.2.9", http_get=get)

        self.assertTrue(info["has_update"])
        self.assertEqual(info["latest_version"], "0.3")

    def test_network_failure_is_reported_not_raised(self):
        get = FakeGet({API_URL: RuntimeError("connection reset")})

        info = update.check_latest("a5yuan/boss-helper", "0.2.2", http_get=get)

        self.assertFalse(info["ok"])
        self.assertFalse(info["has_update"])
        self.assertIn("connection reset", info["error"])

    def test_failed_http_status(self):
        get = FakeGet({API_URL: FakeResponse(status_code=503)})

        info = update.check_latest("a5yuan/boss-helper", "0.2.2", http_get=get)

        self.assertFalse(info["ok"])
        self.assertFalse(info["has_update"])
        self.assertIn("503", info["error"])

    def test_no_release(self):
        get = FakeGet({API_URL: FakeResponse(status_code=404)})

        info = update.check_latest("a5yuan/boss-helper", "0.2.2", http_get=get)

        self.assertFalse(info["ok"])
        self.assertIn("还没有发布过版本", info["error"])

    def test_broken_json(self):
        get = FakeGet({API_URL: FakeResponse(payload=ValueError("bad json"))})

        info = update.check_latest("a5yuan/boss-helper", "0.2.2", http_get=get)

        self.assertFalse(info["ok"])
        self.assertFalse(info["has_update"])
        self.assertIn("解析失败", info["error"])

    def test_unrecognized_tag(self):
        get = FakeGet({API_URL: FakeResponse(payload=_release("nightly", []))})

        info = update.check_latest("a5yuan/boss-helper", "0.2.2", http_get=get)

        self.assertFalse(info["ok"])
        self.assertIn("版本号", info["error"])

    def test_zip_asset_missing(self):
        get = FakeGet({API_URL: FakeResponse(payload=_release("v0.2.3", [
            _asset("notes.txt", "https://dl/notes.txt"),
        ]))})

        info = update.check_latest("a5yuan/boss-helper", "0.2.2", http_get=get)

        self.assertFalse(info["has_update"])
        self.assertIn("zip", info["error"])


class TestVerify(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = os.path.join(self.tmp.name, "pkg.zip")
        self.content = b"hello update"
        with open(self.path, "wb") as handle:
            handle.write(self.content)

    def test_matching_hash(self):
        digest = hashlib.sha256(self.content).hexdigest()
        self.assertEqual(update.verify_sha256(self.path, digest.upper()), digest)

    def test_mismatch_raises(self):
        with self.assertRaises(update.UpdateError):
            update.verify_sha256(self.path, "0" * 64)

    def test_invalid_expected_raises(self):
        with self.assertRaises(update.UpdateError):
            update.verify_sha256(self.path, "")


class TestDownload(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def _dest(self):
        return os.path.join(self.tmp.name, "pkg.zip")

    def test_success_writes_file_and_progress(self):
        content = b"a" * 10 + b"b" * 10
        digest = hashlib.sha256(content).hexdigest()
        get = FakeGet({"https://dl/pkg.zip": FakeResponse(
            content=content, headers={"Content-Length": str(len(content))})})
        seen = []

        result = update.download("https://dl/pkg.zip", self._dest(), digest,
                                 http_get=get, progress=lambda d, t: seen.append((d, t)))

        self.assertEqual(result, digest)
        with open(self._dest(), "rb") as handle:
            self.assertEqual(handle.read(), content)
        self.assertFalse(os.path.exists(self._dest() + ".part"))
        self.assertEqual(seen[-1], (len(content), len(content)))

    def test_hash_mismatch_cleans_part_file(self):
        get = FakeGet({"https://dl/pkg.zip": FakeResponse(content=b"bad")})

        with self.assertRaises(update.UpdateError):
            update.download("https://dl/pkg.zip", self._dest(), "0" * 64, http_get=get)

        self.assertFalse(os.path.exists(self._dest()))
        self.assertFalse(os.path.exists(self._dest() + ".part"))

    def test_http_error_cleans_part_file(self):
        get = FakeGet({"https://dl/pkg.zip": FakeResponse(status_code=500)})

        with self.assertRaises(update.UpdateError):
            update.download("https://dl/pkg.zip", self._dest(), "a" * 64, http_get=get)

        self.assertFalse(os.path.exists(self._dest() + ".part"))

    def test_network_exception_wrapped_and_cleaned(self):
        get = FakeGet({"https://dl/pkg.zip": RuntimeError("timeout")})

        with self.assertRaises(update.UpdateError) as ctx:
            update.download("https://dl/pkg.zip", self._dest(), "a" * 64, http_get=get)

        self.assertIn("timeout", str(ctx.exception))
        self.assertFalse(os.path.exists(self._dest() + ".part"))

    def test_refuses_without_expected_hash(self):
        get = FakeGet({})

        with self.assertRaises(update.UpdateError):
            update.download("https://dl/pkg.zip", self._dest(), "", http_get=get)
        self.assertEqual(get.calls, [])


class TestApplyUpdate(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.install = os.path.join(self.tmp.name, "BOSS直聘助手")
        os.makedirs(self.install)
        with open(os.path.join(self.install, "BOSS直聘助手.exe"), "wb") as handle:
            handle.write(b"old exe")

    def _make_zip(self, files):
        path = os.path.join(self.tmp.name, "update.zip")
        with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as zf:
            for name, content in files.items():
                zf.writestr(name, content)
        return path

    def test_generates_updater_without_touching_install_dir(self):
        zip_path = self._make_zip({
            "BOSS直聘助手/BOSS直聘助手.exe": b"new exe",
            "BOSS直聘助手/_internal/runtime.txt": b"lib",
            "BOSS直聘助手/使用说明.txt": b"readme",
        })
        script = os.path.join(self.tmp.name, "updater.bat")

        result = update.apply_update(zip_path, self.install, process_id=4321,
                                     updater_path=script,
                                     work_dir=self.tmp.name)

        self.assertEqual(result, script)
        with open(os.path.join(self.install, "BOSS直聘助手.exe"), "rb") as handle:
            self.assertEqual(handle.read(), b"old exe", "apply 不能在主进程还活着时换文件")
        with open(script, encoding="utf-8") as handle:
            batch = handle.read()
        self.assertIn("chcp 65001", batch)
        self.assertIn("set \"PID=4321\"", batch)
        self.assertIn("tasklist", batch)
        self.assertIn("robocopy", batch)
        self.assertIn("/MIR", batch)
        self.assertIn("BOSS直聘助手.exe", batch)
        self.assertIn(self.install, batch)
        # 解压目录要留给 updater 当 SRC，不能提前删
        self.assertTrue(glob.glob(os.path.join(self.tmp.name, "boss-helper-update-*")))

    def test_without_pid_waits_by_image_name(self):
        zip_path = self._make_zip({
            "pkg/app.exe": b"new",
            "pkg/_internal/x.txt": b"x",
        })
        script = os.path.join(self.tmp.name, "updater.bat")

        update.apply_update(zip_path, self.install, updater_path=script,
                            work_dir=self.tmp.name)

        with open(script, encoding="utf-8") as handle:
            batch = handle.read()
        self.assertIn("IMAGENAME", batch)
        self.assertNotIn("set \"PID=", batch)

    def test_rejects_package_without_exe(self):
        zip_path = self._make_zip({"readme.txt": b"nothing"})

        with self.assertRaises(update.UpdateError):
            update.apply_update(zip_path, self.install, updater_path="/tmp/na.bat",
                                work_dir=self.tmp.name)

        leftovers = [n for n in os.listdir(self.tmp.name)
                     if n.startswith("boss-helper-update-")]
        self.assertEqual(leftovers, [], "失败时必须清理解压目录")

    def test_rejects_zip_slip(self):
        zip_path = self._make_zip({
            "../evil.txt": b"bad",
            "pkg/app.exe": b"new",
            "pkg/_internal/x.txt": b"x",
        })

        with self.assertRaises(update.UpdateError):
            update.apply_update(zip_path, self.install, updater_path="/tmp/na.bat",
                                work_dir=self.tmp.name)

    def test_missing_zip(self):
        with self.assertRaises(update.UpdateError):
            update.apply_update(os.path.join(self.tmp.name, "nope.zip"), self.install)


if __name__ == "__main__":
    unittest.main()
