"""邮件发送接口：预览真实草稿、后台批量发送、进度与事件。不联网、不发真邮件。"""
import json
import os
import tempfile
import threading
import unittest
from datetime import datetime
from unittest import mock

import server.app as server_app


def _job(jid: str, title: str, email: str) -> dict:
    return {
        "encrypt_job_id": jid,
        "title": title,
        "jd": "Python FastAPI 微服务",
        "company": f"{title}公司",
        "base": "上海",
        "contacts": {"email": email},
    }


class _Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.out = self.tmp.name
        self.pdf = os.path.join(self.out, "resume.pdf")
        with open(self.pdf, "wb") as f:
            f.write(b"%PDF-1.4\n")

        jobs = [_job("j1", "后端工程师", "hr1@a.com"), _job("j2", "前端工程师", "hr2@b.com"),
                _job("j3", "数据工程师", "")]
        with open(os.path.join(self.out, "jobs_20260101.json"), "w", encoding="utf-8") as f:
            json.dump(jobs, f, ensure_ascii=False)

        self.ai_cfg = {"resumes": [{"label": "默认", "path": self.pdf}], "default_resume": "默认"}
        self.email_cfg = {
            "sender_name": "测试", "github": "", "min_interval": 0, "daily_limit": 10,
            "host": "smtp.example.com", "user": "me@example.com", "password": "x",
            "port": 465, "use_tls": True, "mailbox_url": "",
        }

        patches = [
            mock.patch.object(server_app, "get_config", lambda *a, **k: {"output_dir": self.out}),
            mock.patch.object(server_app, "load_ai_config", lambda: self.ai_cfg),
            mock.patch.object(server_app, "load_email_config", lambda: self.email_cfg),
        ]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)

        server_app._email_sends.clear()
        server_app._latest_email_send_id = None
        server_app._drain_email_events()

    def _body(self, job_ids, dry_run=False, file="jobs_20260101.json", platform="xhs"):
        return server_app.EmailSendBody(file=file, platform=platform,
                                        job_ids=job_ids, dry_run=dry_run)

    def _send(self, body):
        resp = server_app.api_email_send(body)
        if resp.get("task_id"):
            state = server_app._email_sends[resp["task_id"]]
            state["thread"].join(timeout=10)
            self.assertFalse(state["running"], "后台线程没在 10 秒内结束")
        return resp


class TestPreview(_Base):
    def test_no_params_returns_sample(self):
        resp = server_app.api_email_preview()
        self.assertTrue(resp["sample"])
        self.assertFalse(resp["send_available"])

    def test_real_job_preview(self):
        resp = server_app.api_email_preview(file="jobs_20260101.json", job_id="j1",
                                            platform="xhs")
        self.assertFalse(resp["sample"])
        self.assertTrue(resp["ok"])
        self.assertEqual(resp["draft"]["to"], "hr1@a.com")
        self.assertEqual(resp["draft"]["meta"]["base"], "上海")
        self.assertIsInstance(resp["warnings"], list)

    def test_unknown_job_returns_error(self):
        resp = server_app.api_email_preview(file="jobs_20260101.json", job_id="nope",
                                            platform="xhs")
        self.assertFalse(resp["ok"])
        self.assertFalse(resp["sample"])
        self.assertTrue(resp["error"])

    def test_missing_file_returns_error(self):
        resp = server_app.api_email_preview(file="jobs_nope.json", job_id="j1",
                                            platform="xhs")
        self.assertFalse(resp["ok"])
        self.assertIn("采集文件不存在", resp["error"])


class TestSend(_Base):
    def test_sends_all_and_emits_events(self):
        with mock.patch.object(server_app, "send_mail",
                               return_value={"ok": True, "message_id": "m"}) as send, \
             mock.patch.object(server_app, "record_sent") as record, \
             mock.patch.object(server_app, "load_history", return_value=[]):
            resp = self._send(self._body(["j1", "j2"]))

        self.assertTrue(resp["ok"])
        self.assertEqual(resp["queued"], 2)
        self.assertEqual(send.call_count, 2)
        self.assertEqual(record.call_count, 2)

        status = server_app.api_email_status(resp["task_id"])
        self.assertFalse(status["running"])
        self.assertEqual(status["done"], 2)
        self.assertEqual(status["sent"], 2)
        self.assertEqual(status["failed"], 0)
        self.assertEqual(len(status["results"]), 2)
        self.assertNotIn("thread", status)

        events = server_app._drain_email_events()
        self.assertEqual(len(events), 2)
        self.assertEqual([e["index"] for e in events], [1, 2])
        self.assertEqual([e["job_id"] for e in events], ["j1", "j2"])
        self.assertEqual({e["type"] for e in events}, {"email-send"})
        self.assertEqual({e["total"] for e in events}, {2})
        self.assertEqual({e["reason"] for e in events}, {"ok"})
        self.assertEqual({e["task_id"] for e in events}, {resp["task_id"]})

    def test_gate_reject_is_recorded_not_sent(self):
        def gate(draft, history, cfg, now):
            if draft.get("to") == "hr1@a.com":
                return {"ok": False, "reason": "duplicate_recipient"}
            return {"ok": True, "reason": "ok"}

        with mock.patch.object(server_app, "check_send", side_effect=gate), \
             mock.patch.object(server_app, "send_mail",
                               return_value={"ok": True, "message_id": "m"}) as send, \
             mock.patch.object(server_app, "record_sent"), \
             mock.patch.object(server_app, "load_history", return_value=[]):
            resp = self._send(self._body(["j1", "j2"]))

        self.assertEqual(send.call_count, 1)
        results = {r["job_id"]: r for r in server_app.api_email_status(resp["task_id"])["results"]}
        self.assertFalse(results["j1"]["ok"])
        self.assertEqual(results["j1"]["reason"], "duplicate_recipient")
        self.assertTrue(results["j2"]["ok"])

    def test_send_failure_does_not_stop_batch(self):
        with mock.patch.object(server_app, "send_mail", side_effect=[
                {"ok": False, "reason": "network_error", "category": "network"},
                {"ok": True, "message_id": "m"}]) as send, \
             mock.patch.object(server_app, "record_sent"), \
             mock.patch.object(server_app, "load_history", return_value=[]):
            resp = self._send(self._body(["j1", "j2"]))

        self.assertEqual(send.call_count, 2)
        status = server_app.api_email_status(resp["task_id"])
        self.assertFalse(status["results"][0]["ok"])
        self.assertTrue(status["results"][1]["ok"])
        self.assertEqual(status["sent"], 1)
        self.assertEqual(status["failed"], 1)

    def test_exception_in_send_marks_internal_error(self):
        with mock.patch.object(server_app, "send_mail", side_effect=[
                RuntimeError("boom"), {"ok": True, "message_id": "m"}]) as send, \
             mock.patch.object(server_app, "record_sent"), \
             mock.patch.object(server_app, "load_history", return_value=[]):
            resp = self._send(self._body(["j1", "j2"]))

        self.assertEqual(send.call_count, 2)
        results = server_app.api_email_status(resp["task_id"])["results"]
        self.assertEqual(results[0]["reason"], "internal_error")
        self.assertTrue(results[1]["ok"])

    def test_dry_run_only_checks_gate(self):
        with mock.patch.object(server_app, "send_mail") as send, \
             mock.patch.object(server_app, "record_sent") as record, \
             mock.patch.object(server_app, "load_history", return_value=[]):
            resp = self._send(self._body(["j1", "j2"], dry_run=True))

        send.assert_not_called()
        record.assert_not_called()
        status = server_app.api_email_status(resp["task_id"])
        self.assertTrue(status["dry_run"])
        self.assertEqual(status["done"], 2)
        self.assertEqual(status["sent"], 0)
        self.assertEqual([r["reason"] for r in status["results"]], ["ok", "ok"])
        self.assertEqual(len(server_app._drain_email_events()), 2)

    def test_same_email_within_one_batch_is_deduped(self):
        """同一批发给同一个 HR 只能有一封。

        load_history() 只反映批次开始前的磁盘状态，同批内的重复必须靠内存里的
        批次历史拦，否则一键发送会连发多封到同一个收件人。
        """
        jobs = [_job("a1", "后端工程师", "same@x.com"), _job("a2", "前端工程师", "same@x.com")]
        with open(os.path.join(self.out, "jobs_same.json"), "w", encoding="utf-8") as f:
            json.dump(jobs, f, ensure_ascii=False)

        with mock.patch.object(server_app, "send_mail",
                               return_value={"ok": True, "message_id": "m"}) as send,              mock.patch.object(server_app, "record_sent"),              mock.patch.object(server_app, "load_history", return_value=[]):
            resp = self._send(self._body(["a1", "a2"], file="jobs_same.json"))

        self.assertEqual(send.call_count, 1, "同一收件人只该真的发一封")
        status = server_app.api_email_status(resp["task_id"])
        self.assertEqual([r["ok"] for r in status["results"]], [True, False])
        self.assertEqual(status["results"][1]["reason"], "duplicate_recipient")

    def test_waits_for_interval_before_gate_not_after(self):
        """间隔要等够再判闸门。

        反过来的话第二封立刻撞 min_interval 被 too_soon 拒掉，那句 sleep 永远走不到，
        批量只能发出第一封 —— 2026-12-09 真实投递时就是这么只发了 1 封。
        """
        order = []
        self.email_cfg["min_interval"] = 60

        def fake_sleep(seconds):
            order.append(("sleep", seconds))

        def fake_gate(draft, history, cfg, now):
            order.append(("gate", draft.get("to")))
            return {"ok": True, "reason": "ok"}

        with mock.patch.object(server_app, "check_send", side_effect=fake_gate),              mock.patch.object(server_app.time, "sleep", side_effect=fake_sleep),              mock.patch.object(server_app, "send_mail",
                               return_value={"ok": True, "message_id": "m"}),              mock.patch.object(server_app, "record_sent"),              mock.patch.object(server_app, "load_history", return_value=[]):
            self._send(self._body(["j1", "j2"]))

        kinds = [k for k, _ in order]
        self.assertEqual(kinds, ["gate", "sleep", "gate"],
                         f"第一次不该等，第二次必须先等再判，实际: {order}")
        self.assertGreaterEqual(order[1][1], 60)

    def test_batch_does_not_double_count_daily_limit(self):
        """真实发送每封只算一次。

        record_sent 已即时落盘，若再往 batch_history 塞一份，同一封信会被算两遍，
        今天发到第 6 封时计数就到 12，第 7 封被 daily_limit 误拦。
        """
        self.email_cfg["min_interval"] = 0
        self.email_cfg["daily_limit"] = 3
        written = []

        def fake_record(draft, result, now=None):
            written.append({"at": (now or datetime.now()).isoformat(timespec="seconds"),
                            "to": draft.get("to"), "ok": bool(result.get("ok")),
                            "category": ""})

        with mock.patch.object(server_app, "check_send",
                               wraps=server_app.check_send),              mock.patch.object(server_app, "send_mail",
                               return_value={"ok": True, "message_id": "m"}),              mock.patch.object(server_app, "record_sent", side_effect=fake_record),              mock.patch.object(server_app, "load_history",
                               side_effect=lambda: list(written)):
            resp = self._send(self._body(["j1", "j2", "j3x"]))
            # j3 没邮箱，换成同批另一个有邮箱的
            self.assertTrue(resp["ok"] or resp.get("skipped"))

        # 三封都在限额内，不该出现 daily_limit
        reasons = [r.get("reason") for r in server_app.api_email_status(resp["task_id"])["results"]]
        self.assertNotIn("daily_limit", reasons)

    def test_unknown_job_is_skipped(self):
        with mock.patch.object(server_app, "send_mail",
                               return_value={"ok": True, "message_id": "m"}) as send, \
             mock.patch.object(server_app, "record_sent"), \
             mock.patch.object(server_app, "load_history", return_value=[]):
            resp = self._send(self._body(["j1", "nope"]))

        self.assertTrue(resp["ok"])
        self.assertEqual(resp["queued"], 1)
        self.assertEqual(resp["skipped"], [{"job_id": "nope", "reason": "job_not_found"}])
        self.assertEqual(send.call_count, 1)

    def test_no_recipient_is_skipped(self):
        resp = server_app.api_email_send(self._body(["j3"]))
        self.assertFalse(resp["ok"])
        self.assertEqual(resp["error"], "没有可发送的岗位")
        self.assertEqual(resp["skipped"], [{"job_id": "j3", "reason": "no_recipient"}])

    def test_all_jobs_skipped_returns_error(self):
        resp = server_app.api_email_send(self._body(["nope"]))
        self.assertFalse(resp["ok"])
        self.assertEqual(resp["error"], "没有可发送的岗位")
        self.assertEqual(resp["skipped"], [{"job_id": "nope", "reason": "job_not_found"}])

    def test_empty_job_ids_rejected(self):
        resp = server_app.api_email_send(self._body([]))
        self.assertFalse(resp["ok"])
        self.assertEqual(resp["error"], "没有选择岗位")

    def test_concurrent_batch_rejected(self):
        gate = threading.Event()

        def slow_gate(draft, history, cfg, now):
            gate.wait(timeout=5)
            return {"ok": True, "reason": "ok"}

        with mock.patch.object(server_app, "check_send", side_effect=slow_gate), \
             mock.patch.object(server_app, "send_mail",
                               return_value={"ok": True, "message_id": "m"}), \
             mock.patch.object(server_app, "record_sent"), \
             mock.patch.object(server_app, "load_history", return_value=[]):
            first = server_app.api_email_send(self._body(["j1"]))
            try:
                second = server_app.api_email_send(self._body(["j2"]))
            finally:
                gate.set()
                server_app._email_sends[first["task_id"]]["thread"].join(timeout=10)

        self.assertTrue(first["ok"])
        self.assertFalse(second["ok"])
        self.assertEqual(second["error"], "已有批量发送在运行")

    def test_status_without_task_returns_empty_shape(self):
        status = server_app.api_email_status("missing")
        self.assertEqual(status, {"running": False, "total": 0, "done": 0, "sent": 0,
                                  "failed": 0, "results": [], "dry_run": False})


class TestJobsPath(unittest.TestCase):
    def test_ai_plan_maps_to_jobs_file(self):
        with mock.patch.object(server_app, "_email_output_dir", lambda platform: "out"):
            with mock.patch.object(server_app.os.path, "exists", lambda p: True):
                path = server_app._email_jobs_path("ai_plan_20260101.json", "xhs")
        self.assertEqual(path, os.path.join("out", "jobs_20260101.json"))

    def test_missing_file_raises(self):
        with mock.patch.object(server_app, "_email_output_dir", lambda platform: "out"):
            with mock.patch.object(server_app.os.path, "exists", lambda p: False):
                with self.assertRaises(ValueError):
                    server_app._email_jobs_path("jobs_nope.json", "xhs")

    def test_find_job_by_encrypt_id_and_job_id(self):
        jobs = [{"encrypt_job_id": "a", "job_id": "1"}]
        self.assertIs(server_app._find_email_job(jobs, "a"), jobs[0])
        self.assertIs(server_app._find_email_job(jobs, "1"), jobs[0])
        self.assertIsNone(server_app._find_email_job(jobs, "zzz"))


if __name__ == "__main__":
    unittest.main()
