"""发送闸门：五条规则的顺序、边界与坏输入。纯逻辑，不联网、不写文件。"""
import unittest
from datetime import datetime, timedelta

from src.email.guard import DEFAULT_DAILY_LIMIT, DEFAULT_MIN_INTERVAL, check_send

NOW = datetime(2026, 12, 8, 12, 0, 0)
CFG = {"daily_limit": DEFAULT_DAILY_LIMIT, "min_interval": DEFAULT_MIN_INTERVAL}


def _draft(to="hr@example.com") -> dict:
    return {"to": to, "subject": "应聘", "body": "您好"}


def _row(to="someone@example.com", at=None, ok=True, **extra) -> dict:
    row = {"to": to, "at": (at or NOW - timedelta(hours=2)).isoformat(timespec="seconds")}
    if ok is not None:
        row["ok"] = ok
    row.update(extra)
    return row


class TestRules(unittest.TestCase):
    def test_no_recipient(self):
        for to in ("", "   ", None, "not-an-email"):
            with self.subTest(to=to):
                result = check_send(_draft(to=to), [], CFG, NOW)
                self.assertEqual(result, {"ok": False, "reason": "no_recipient"})

    def test_duplicate_recipient(self):
        history = [_row(to="HR@Example.com")]
        result = check_send(_draft(to="hr@example.com"), history, CFG, NOW)
        self.assertEqual(result, {"ok": False, "reason": "duplicate_recipient"})

    def test_duplicate_domain_today(self):
        history = [_row(to="other@example.com", at=NOW - timedelta(hours=1))]
        result = check_send(_draft(to="hr@example.com"), history, CFG, NOW)
        self.assertEqual(result, {"ok": False, "reason": "duplicate_domain_today"})

    def test_daily_limit(self):
        history = [_row(to=f"u{i}@d{i}.example", at=NOW - timedelta(hours=3))
                   for i in range(10)]
        result = check_send(_draft(to="hr@fresh.example"), history, CFG, NOW)
        self.assertEqual(result, {"ok": False, "reason": "daily_limit"})

    def test_too_soon(self):
        history = [_row(to="other@other.example", at=NOW - timedelta(seconds=30))]
        result = check_send(_draft(to="hr@example.com"), history, CFG, NOW)
        self.assertEqual(result, {"ok": False, "reason": "too_soon"})

    def test_ok(self):
        history = [_row(to="other@other.example", at=NOW - timedelta(hours=2))]
        result = check_send(_draft(), history, CFG, NOW)
        self.assertEqual(result, {"ok": True, "reason": "ok"})


class TestDuplicateRecipientIsPermanent(unittest.TestCase):
    def test_thirty_days_ago_still_blocks(self):
        history = [_row(to="hr@example.com", at=NOW - timedelta(days=30))]
        result = check_send(_draft(), history, CFG, NOW)
        self.assertEqual(result["reason"], "duplicate_recipient")

    def test_failed_send_does_not_block(self):
        history = [_row(to="hr@example.com", at=NOW - timedelta(hours=5), ok=False)]
        self.assertEqual(check_send(_draft(), history, CFG, NOW)["reason"], "ok")

    def test_missing_ok_key_counts_as_sent(self):
        """历史行缺 ok 键按发过处理：宁拒勿放。"""
        history = [_row(to="hr@example.com", ok=None)]
        self.assertEqual(check_send(_draft(), history, CFG, NOW)["reason"],
                         "duplicate_recipient")


class TestRecipientHardFailure(unittest.TestCase):
    """收件人被服务器拒收是永久失败；网络类临时失败必须允许重试。"""

    @staticmethod
    def _failure(category: str, to: str = "hr@example.com",
                 reason: str = "recipient_refused") -> dict:
        return {"to": to, "at": (NOW - timedelta(days=3)).isoformat(timespec="seconds"),
                "ok": False, "reason": reason, "category": category}

    def test_same_address_recipient_failure_blocks(self):
        history = [self._failure("recipient")]
        self.assertEqual(check_send(_draft(), history, CFG, NOW),
                         {"ok": False, "reason": "recipient_hard_failed"})

    def test_network_failure_allows_retry(self):
        history = [self._failure("network", reason="network_error")]
        self.assertEqual(check_send(_draft(), history, CFG, NOW)["reason"], "ok")

    def test_unknown_failure_allows_retry(self):
        history = [self._failure("unknown", reason="unknown_error")]
        self.assertEqual(check_send(_draft(), history, CFG, NOW)["reason"], "ok")

    def test_legacy_failure_without_category_allows_retry(self):
        row = {"to": "hr@example.com", "at": (NOW - timedelta(days=3)).isoformat(timespec="seconds"),
               "ok": False, "reason": "recipient_refused"}
        self.assertEqual(check_send(_draft(), [row], CFG, NOW)["reason"], "ok")

    def test_recipient_failure_for_other_address_does_not_block(self):
        history = [self._failure("recipient", to="other@other.example")]
        self.assertEqual(check_send(_draft(), history, CFG, NOW)["reason"], "ok")

    def test_duplicate_recipient_wins_over_hard_failure(self):
        """顺序：成功发过优先报 duplicate_recipient，再报 recipient_hard_failed。"""
        history = [_row(to="hr@example.com"), self._failure("recipient")]
        self.assertEqual(check_send(_draft(), history, CFG, NOW)["reason"],
                         "duplicate_recipient")


class TestDomainToday(unittest.TestCase):
    def test_same_domain_next_day_passes(self):
        history = [_row(to="other@example.com", at=NOW - timedelta(days=1))]
        result = check_send(_draft(), history, CFG, NOW)
        self.assertEqual(result["reason"], "ok")

    def test_same_domain_today_blocks(self):
        history = [_row(to="a@example.com", at=NOW - timedelta(minutes=5))]
        self.assertEqual(check_send(_draft(to="b@example.com"), history, CFG, NOW)["reason"],
                         "duplicate_domain_today")

    def test_case_insensitive_domain(self):
        history = [_row(to="a@Example.COM", at=NOW - timedelta(minutes=5))]
        self.assertEqual(check_send(_draft(to="b@example.com"), history, CFG, NOW)["reason"],
                         "duplicate_domain_today")


class TestIntervalBoundary(unittest.TestCase):
    def test_fifty_nine_seconds_rejected(self):
        history = [_row(to="other@other.example", at=NOW - timedelta(seconds=59))]
        self.assertEqual(check_send(_draft(), history, CFG, NOW)["reason"], "too_soon")

    def test_sixty_one_seconds_passes(self):
        history = [_row(to="other@other.example", at=NOW - timedelta(seconds=61))]
        self.assertEqual(check_send(_draft(), history, CFG, NOW)["reason"], "ok")

    def test_zero_interval_is_unlimited(self):
        history = [_row(to="other@other.example", at=NOW - timedelta(seconds=1))]
        cfg = {"daily_limit": 10, "min_interval": 0}
        self.assertEqual(check_send(_draft(), history, cfg, NOW)["reason"], "ok")


class TestLimitsZeroMeansUnlimited(unittest.TestCase):
    def test_zero_daily_limit_is_unlimited(self):
        history = [_row(to=f"u{i}@d{i}.example", at=NOW - timedelta(hours=4))
                   for i in range(50)]
        cfg = {"daily_limit": 0, "min_interval": 0}
        self.assertEqual(check_send(_draft(to="hr@fresh.example"), history, cfg, NOW)["reason"],
                         "ok")

    def test_defaults_used_when_cfg_empty(self):
        self.assertEqual(check_send(_draft(), [], {}, NOW), {"ok": True, "reason": "ok"})


class TestBadInputDoesNotCrash(unittest.TestCase):
    def test_history_domain_unparseable(self):
        history = [_row(to="not-an-email", at=NOW - timedelta(minutes=5))]
        result = check_send(_draft(to="hr@example.com"), history, CFG, NOW)
        self.assertEqual(result["reason"], "ok")

    def test_draft_with_multiple_at(self):
        result = check_send(_draft(to="a@b@example.com"), [], CFG, NOW)
        self.assertEqual(result, {"ok": True, "reason": "ok"})

    def test_bad_at_rows_are_skipped(self):
        history = [{"to": "x@y.example", "at": "不是时间", "ok": True},
                   {"to": "z@w.example", "at": None, "ok": True},
                   "not-a-dict"]
        result = check_send(_draft(to="hr@fresh.example"), history, CFG, NOW)
        self.assertEqual(result["reason"], "ok")

    def test_timezone_aware_at_does_not_raise(self):
        history = [{"to": "x@y.example",
                    "at": "2026-12-08T10:00:00+08:00", "ok": True}]
        result = check_send(_draft(to="hr@fresh.example"), history, CFG, NOW)
        self.assertIn(result["reason"], ("ok", "too_soon", "duplicate_domain_today"))

    def test_timezone_aware_now_does_not_raise(self):
        """调用方传带时区的 now 时不能因为 naive/aware 混比而崩。"""
        from datetime import timezone
        history = [{"to": "x@y.example",
                    "at": "2026-12-08T10:00:00+00:00", "ok": True}]
        result = check_send(_draft(to="hr@fresh.example"), history, CFG,
                            NOW.replace(tzinfo=timezone.utc))
        self.assertIn(result["reason"], ("ok", "too_soon", "duplicate_domain_today"))

    def test_non_dict_history(self):
        self.assertEqual(check_send(_draft(), None, CFG, NOW)["reason"], "ok")

    def test_non_dict_draft(self):
        self.assertEqual(check_send("坏草稿", [], CFG, NOW)["reason"], "no_recipient")

    def test_invalid_cfg_types_fall_back(self):
        cfg = {"daily_limit": "很多", "min_interval": "很久"}
        self.assertEqual(check_send(_draft(), [], cfg, NOW)["reason"], "ok")


if __name__ == "__main__":
    unittest.main()
