"""HR 回复记录：按邮箱反查岗位、写状态、追加事件流。"""
import json
import os
import tempfile
import unittest
from unittest import mock

from src.email import replies
from src.tracking import Tracker, track_key


def _job(sid: str, eid: str, title: str, email: str) -> dict:
    return {"security_id": sid, "encrypt_job_id": eid, "title": title,
            "contacts": {"email": email}}


class _Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.out = self.tmp.name
        self.jobs = [
            _job("s1", "e1", "后端工程师", "hr@a.com"),
            _job("s2", "e2", "前端工程师", "HR@A.com"),      # 大小写不同，同一个收件人
            _job("s3", "e3", "数据工程师", "jobs@b.com"),
        ]
        self.path = os.path.join(self.out, "jobs_20260101.json")
        with open(self.path, "w", encoding="utf-8") as f:
            json.dump(self.jobs, f, ensure_ascii=False)

        patcher = mock.patch.object(replies, "_output_dir", lambda platform: self.out)
        patcher.start()
        self.addCleanup(patcher.stop)

    def _tracker(self) -> Tracker:
        return Tracker(path=os.path.join(self.out, "tracking.json"))

    def _events(self) -> list:
        path = os.path.join(self.out, "email_replies.jsonl")
        if not os.path.exists(path):
            return []
        with open(path, "r", encoding="utf-8") as f:
            return [json.loads(line) for line in f if line.strip()]


class TestFindJobsByEmail(_Base):
    def test_case_insensitive(self):
        hits, path = replies.find_jobs_by_email("HR@a.COM", "xhs")
        self.assertEqual(path, self.path)
        self.assertEqual({h["encrypt_job_id"] for h in hits}, {"e1", "e2"},
                         "大小写不同的同一个邮箱应该都命中")

    def test_unknown_email_returns_empty(self):
        hits, _ = replies.find_jobs_by_email("nobody@x.com", "xhs")
        self.assertEqual(hits, [])

    def test_empty_email_returns_empty(self):
        hits, path = replies.find_jobs_by_email("", "xhs")
        self.assertEqual((hits, path), ([], ""))

    def test_no_data_file(self):
        with mock.patch.object(replies, "_latest_jobs_file", lambda platform: ""):
            hits, path = replies.find_jobs_by_email("hr@a.com", "xhs")
        self.assertEqual((hits, path), ([], ""))


class TestRecordReply(_Base):
    def test_records_reply_on_every_matching_job(self):
        out = replies.record_reply("hr@a.com", "interview", "周三下午两点", "xhs")
        self.assertTrue(out["ok"])
        self.assertEqual(out["jobs"], 2)

        tracker = self._tracker()
        for eid in ("e1", "e2"):
            rec = tracker.get(eid)
            self.assertEqual(rec["status"], "applied")
            self.assertEqual(rec["reply_kind"], "interview")
            self.assertEqual(rec["reply_label"], "面试邀约")
            self.assertEqual(rec["reply_note"], "周三下午两点")
            self.assertTrue(rec["replied_at"])

    def test_appends_event_stream(self):
        replies.record_reply("hr@a.com", "auto", "", "xhs")
        replies.record_reply("hr@a.com", "interview", "约面试", "xhs")
        events = self._events()
        self.assertEqual([e["kind"] for e in events], ["auto", "interview"],
                         "同一个 HR 的多次回复都要留在事件流里，不能被覆盖")

    def test_rejects_unknown_kind(self):
        with self.assertRaises(replies.ReplyError):
            replies.record_reply("hr@a.com", "whatever", "", "xhs")

    def test_rejects_unknown_address(self):
        with self.assertRaises(replies.ReplyError):
            replies.record_reply("nobody@x.com", "info", "", "xhs")

    def test_rejects_empty_address(self):
        with self.assertRaises(replies.ReplyError):
            replies.record_reply("   ", "info", "", "xhs")

    def test_existing_status_note_is_not_lost(self):
        """人自己写的备注不能被回复覆盖掉。"""
        tracker = self._tracker()
        tracker.update("e3", {"status": "applied", "note": "我自己记的备注"})
        replies.record_reply("jobs@b.com", "reject", "", "xhs")
        rec = tracker.get("e3")
        self.assertEqual(rec["status"], "applied")
        self.assertEqual(rec["reply_kind"], "reject")
        self.assertEqual(rec["note"], "我自己记的备注")

    def test_track_key_used_consistently(self):
        """回复写进去的 key 必须和复核页读的是同一个，否则角标永远不亮。"""
        replies.record_reply("jobs@b.com", "interview", "", "xhs")
        key = track_key("s3", "e3")
        self.assertIn(key, self._tracker().all())


if __name__ == "__main__":
    unittest.main()
