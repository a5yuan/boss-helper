"""在线状态批量预取：走真实 run_collection，数 CDP evaluate 次数。

判据是用户可观察的结果：
- 适配器实现 probe_online_batch 时，N 张卡片只发 1 次 evaluate；
- 没实现时退回逐卡 probe_online，N 张卡片 N 次 evaluate；
- 批量实现抛异常时采集不崩，仍然逐卡探完并写出 JSON。
"""
import glob
import json
import os
import tempfile
import unittest
from unittest import mock

from src.collector import run_collection

N = 40  # 与实测的一页卡片数一致：这批改动要把 N 次往返压成 1 次


class FakeBrowser:
    """页面门面的假实现：只记录 URL，不做任何 I/O。"""

    def __init__(self, config=None):
        self.config = config
        self.port = 0
        self.ws = None
        self.should_stop = None
        self.url = "https://batch.example/jobs?q=python"

    def try_connect_existing(self):
        return True

    def launch(self, start_url=None):
        return True

    def close(self):
        pass

    def list_pages(self):
        return [{"type": "page", "url": self.url,
                 "webSocketDebuggerUrl": "ws://fake"}]

    def connect_ws(self, ws_url):
        self.ws = ws_url
        return True

    def evaluate(self, expression, await_promise=False, timeout=30):
        if expression == "location.href":
            return self.url
        return None

    def get_value(self, result):
        return result

    def disconnect(self):
        pass

    def bring_to_front(self):
        pass

    def native_click(self, x, y):
        pass

    def send_cdp(self, method, params=None, timeout=30, stop_check=None):
        return {}


class QuietController:
    def __init__(self):
        self.logs = []
        self.final_state = None

    def log(self, msg="", level="info", end="\n"):
        self.logs.append(str(msg))

    def progress(self, done, total, stats=None):
        pass

    def status(self, state, detail=None):
        self.final_state = state

    def wait_user(self, reason, kind="confirm"):
        raise AssertionError(f"批量探针流程不该等待人工输入: {reason}")

    def should_stop(self):
        return False

    def should_pause(self):
        return False


class CountingPage:
    """统计 evaluate 次数，按请求返回批量包装或单卡探针。"""

    def __init__(self, probes):
        self.probes = probes
        self.evaluate_calls = 0

    def evaluate(self, expression, await_promise=False, timeout=30):
        self.evaluate_calls += 1
        if expression.startswith("batch:"):
            sids = json.loads(expression[len("batch:"):])
            return json.dumps({
                "ok": True,
                "probes": {sid: self.probes[sid] for sid in sids if sid in self.probes},
            })
        sid = expression[len("single:"):]
        return json.dumps(self.probes[sid])

    def get_value(self, result):
        return result


class BaseAdapter:
    """只实现逐卡探针的适配器；批量子类在此之上加一次 evaluate。"""

    site = "batch"
    display_name = "批量平台"
    delivery_mode = "prefill_chat"

    def __init__(self, page, jobs, details):
        self.page = page
        self.jobs = jobs
        self.details = details
        self.single_calls = 0

    def owns_url(self, url):
        return "batch.example" in (url or "")

    def pick_target(self, targets):
        targets = [p for p in (targets or []) if self.owns_url(p.get("url", ""))]
        return targets[0] if targets else None

    def home_url(self):
        return "https://batch.example/jobs"

    def login_url(self):
        return "https://batch.example/login"

    def reload(self):
        return {"ok": True, "reason": ""}

    def scroll_list(self):
        return {"ok": True, "reason": ""}

    def scroll_detail(self):
        return {"ok": True, "reason": ""}

    def scroll_position(self):
        return {"ok": True, "scrollTop": 0}

    def probe_login(self):
        return {"state": "in", "source": "batch"}

    def search_url(self, criteria):
        return f"https://batch.example/jobs?q={criteria.get('query', '')}"

    def matches_criteria(self, url, criteria):
        return True

    def wait_results(self, timeout=14.0):
        return {"ok": True, "state": "ready", "reason": ""}

    def probe_online(self, job_id):
        self.single_calls += 1
        raw = self.page.get_value(self.page.evaluate("single:" + str(job_id)))
        return json.loads(raw)

    def list_jobs(self):
        return {"ok": True, "reason": "", "jobs": list(self.jobs)}

    def click_card(self, job_id):
        return {"ok": True, "index": 0, "total": len(self.jobs), "reason": ""}

    def read_detail(self, job_id):
        return dict(self.details[job_id])

    def open_chat(self, job_id):
        return {"ok": True, "reason": ""}

    def open_conversation(self, hints, timeout=12.0):
        return {"ok": True, "input_ready": True}

    def chat_input_ready(self):
        return True

    def chat_url(self):
        return "https://batch.example/chat"

    def fill_greeting(self, text, attempts=4):
        return {"ok": True, "length": len(text)}

    def apply_state(self, job_id):
        return {"ok": False, "reason": "unsupported"}

    def apply(self, job_id):
        return {"ok": False, "reason": "unsupported", "submitted": False}

    def send_message(self, text):
        return {"ok": False, "reason": "unsupported", "sent": False,
                "length": 0, "evidence": {}}


class BatchAdapter(BaseAdapter):
    def __init__(self, page, jobs, details, fail_batch=False):
        super().__init__(page, jobs, details)
        self.fail_batch = fail_batch
        self.batch_calls = 0

    def probe_online_batch(self, job_ids):
        self.batch_calls += 1
        if self.fail_batch:
            raise RuntimeError("batch exploded")
        sids = [str(j) for j in job_ids]
        raw = self.page.get_value(
            self.page.evaluate("batch:" + json.dumps(sids)))
        return json.loads(raw)["probes"]


def _fixture():
    jobs, details, probes = [], {}, {}
    for i in range(N):
        jid = f"job-{i}"
        jobs.append({
            "job_id": jid,
            "title": f"岗位-{i}",
            "salary": f"{10 + i}-{20 + i}K",
            "area": f"区域-{i}",
            "company": f"公司-{i}",
            "raw": {},
        })
        details[jid] = {
            "success": True,
            "title": f"岗位-{i}",
            "salary": f"{10 + i}-{20 + i}K",
            "company": f"公司-{i}",
            "location": f"杭州·区域-{i}",
            "area": f"区域-{i}",
            "experience": "3-5年",
            "degree": "本科",
            "address": f"区域-{i}文三路",
            "encrypt_job_id": f"enc-{i}",
            "boss_active": "今日活跃",
            "platform": "batch",
            "jd": f"负责第 {i} 个方向。",
            "skills": [], "welfare": [], "job_labels": [],
            "company_labels": [], "company_stage": "A轮",
            "company_scale": "100-499人", "industry": "互联网",
            "boss_name": "王女士", "boss_title": "HR",
        }
        probes[jid] = {"ok": True, "online": True, "source": "batch",
                       "evidence": {}}
    return jobs, details, probes


def _run(adapter):
    ctrl = QuietController()
    with tempfile.TemporaryDirectory() as out_dir:
        config = {"output_dir": out_dir}
        with mock.patch("src.collector.BrowserManager", FakeBrowser), \
                mock.patch("src.collector.get_config", return_value=config), \
                mock.patch("src.storage.events.get_config", return_value=config), \
                mock.patch("src.collector.create_adapter", return_value=adapter), \
                mock.patch("src.collector._interruptible_sleep"):
            result = run_collection(
                count=N, site="batch", query="python", keyword_search=True,
                tag="batchprobe", speed="fast", controller=ctrl,
            )
        files = glob.glob(os.path.join(out_dir, "*.json"))
        saved = []
        if files:
            with open(files[0], encoding="utf-8") as f:
                saved = json.load(f)
    return result, ctrl, files, saved


class TestBatchProbeRun(unittest.TestCase):
    def test_batch_mode_uses_one_evaluate_for_all_cards(self):
        jobs, details, probes = _fixture()
        page = CountingPage(probes)
        adapter = BatchAdapter(page, jobs, details)

        result, ctrl, files, saved = _run(adapter)

        self.assertEqual(ctrl.final_state, "done")
        self.assertEqual(result["success"], N)
        self.assertEqual(adapter.batch_calls, 1)
        self.assertEqual(adapter.single_calls, 0)
        self.assertEqual(page.evaluate_calls, 1)
        self.assertEqual(len(saved), N)
        self.assertEqual(len(files), 1)

    def test_without_batch_method_falls_back_to_one_probe_per_card(self):
        jobs, details, probes = _fixture()
        page = CountingPage(probes)
        adapter = BaseAdapter(page, jobs, details)

        result, ctrl, files, saved = _run(adapter)

        self.assertEqual(ctrl.final_state, "done")
        self.assertEqual(result["success"], N)
        self.assertEqual(adapter.single_calls, N)
        self.assertEqual(page.evaluate_calls, N)
        self.assertEqual(len(saved), N)

    def test_batch_failure_falls_back_to_single_and_still_writes_json(self):
        jobs, details, probes = _fixture()
        page = CountingPage(probes)
        adapter = BatchAdapter(page, jobs, details, fail_batch=True)

        result, ctrl, files, saved = _run(adapter)

        self.assertEqual(ctrl.final_state, "done")
        self.assertEqual(result["success"], N)
        self.assertEqual(adapter.batch_calls, 1)
        self.assertEqual(adapter.single_calls, N)
        self.assertEqual(page.evaluate_calls, N)
        self.assertEqual(len(saved), N)


if __name__ == "__main__":
    unittest.main()
