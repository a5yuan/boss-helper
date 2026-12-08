"""发送闸门：纯逻辑，只 import 标准库，不做任何 I/O。

默认值放这里，``src/config.py`` 从这里 import，保持单一来源。

约束来自 docs/adr/0009-xiaohongshu-email-channel.md 第 3 节：主邮箱信誉是全局的，
一次群发被判 spam 之后所有正常邮件都受影响，所以闸门宁可拒发也不放行。
"""

from datetime import datetime

DEFAULT_DAILY_LIMIT = 10
DEFAULT_MIN_INTERVAL = 60


def _normalize_address(value) -> str:
    """收件人归一化：去空白、转小写。非字符串按空处理。"""
    return str(value or "").strip().lower()


def _domain(address: str) -> str:
    """取 ``@`` 后的域名（按最后一个 ``@`` 切）。

    对 ``not-an-email``、空串、多个 ``@`` 等输入不崩；取不到返回空串。
    """
    if "@" not in address:
        return ""
    domain = address.rsplit("@", 1)[-1].strip()
    return domain


def _parse_at(value) -> datetime | None:
    """解析历史里的 ``at``。失败返回 None（该行跳过）。

    带时区的先转成本地墙钟再去掉 tzinfo，否则和 naive 的 ``now`` 比较会抛
    ``TypeError``。
    """
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        parsed = datetime.fromisoformat(value.strip())
    except ValueError:
        return None
    if parsed.tzinfo is not None:
        parsed = parsed.astimezone().replace(tzinfo=None)
    return parsed


def _is_sent(row: dict) -> bool:
    """这一行算不算「发过」。缺 ``ok`` 键按 True 处理：宁拒勿放。"""
    return bool(row.get("ok", True))


def _limit(cfg: dict, key: str, default: int) -> int:
    """从 cfg 取整数阈值；非法类型回落默认值。"""
    try:
        return int(cfg.get(key, default))
    except (TypeError, ValueError):
        return default


def _sent_rows(history) -> list[dict]:
    """只留「发过」的行。非 dict 行直接丢弃。"""
    if not isinstance(history, list):
        return []
    return [row for row in history if isinstance(row, dict) and _is_sent(row)]


def _failed_rows(history) -> list[dict]:
    """只留发送失败的行（``ok`` 为假）。非 dict 行直接丢弃。"""
    if not isinstance(history, list):
        return []
    return [row for row in history if isinstance(row, dict) and not _is_sent(row)]


def _is_recipient_hard_failure(row: dict) -> bool:
    """这一行是不是「收件人被服务器拒收」的永久失败。

    只有 ``category == "recipient"`` 才算。``network`` / ``unknown`` 是临时问题，
    必须允许重试，不能因为一次网络抖动就永久拉黑一个地址。
    """
    return str(row.get("category") or "") == "recipient"


def check_send(draft: dict, history: list[dict], cfg: dict, now: datetime) -> dict:
    """判断这封草稿能不能发，返回严格 ``{"ok": bool, "reason": str}``。

    规则顺序不可换（先便宜的本地判断，再查历史）：

    1. 收件人为空或不含 ``@`` → ``no_recipient``
    2. 历史里成功发过同一收件人 → ``duplicate_recipient``（永久，不看时间）
    3. 历史里同一收件人被服务器拒收过（``category == "recipient"``）→
       ``recipient_hard_failed``。永久失败不再试，反复投坏地址只会伤发件箱信誉；
       ``network`` / ``unknown`` 是临时问题，不触发这条
    4. 历史里当天成功发过同一公司域 → ``duplicate_domain_today``
    5. 当天成功发送数 >= ``daily_limit`` → ``daily_limit``（<= 0 视为不限）
    6. 距最近一次成功发送不足 ``min_interval`` 秒 → ``too_soon``（<= 0 视为不限）
    7. 全过 → ``ok``

    ``now`` 必须由调用方注入，模块内不调用 ``datetime.now()``。
    """
    draft = draft if isinstance(draft, dict) else {}
    cfg = cfg if isinstance(cfg, dict) else {}
    if getattr(now, "tzinfo", None) is not None:
        # 和 _parse_at 一样统一成本地墙钟，避免调用方传 aware now 时比较抛 TypeError
        now = now.astimezone().replace(tzinfo=None)

    to = _normalize_address(draft.get("to"))
    if not to or "@" not in to:
        return {"ok": False, "reason": "no_recipient"}

    sent = _sent_rows(history)
    to_domain = _domain(to)

    for row in sent:
        if _normalize_address(row.get("to")) == to:
            return {"ok": False, "reason": "duplicate_recipient"}

    for row in _failed_rows(history):
        if _normalize_address(row.get("to")) == to and _is_recipient_hard_failure(row):
            return {"ok": False, "reason": "recipient_hard_failed"}

    today = now.date()
    today_count = 0
    latest_at = None
    for row in sent:
        at = _parse_at(row.get("at"))
        if at is None:
            continue
        if at.date() == today:
            today_count += 1
        if latest_at is None or at > latest_at:
            latest_at = at
        row_domain = _domain(_normalize_address(row.get("to")))
        if to_domain and row_domain and row_domain == to_domain and at.date() == today:
            return {"ok": False, "reason": "duplicate_domain_today"}

    daily_limit = _limit(cfg, "daily_limit", DEFAULT_DAILY_LIMIT)
    if daily_limit > 0 and today_count >= daily_limit:
        return {"ok": False, "reason": "daily_limit"}

    min_interval = _limit(cfg, "min_interval", DEFAULT_MIN_INTERVAL)
    if min_interval > 0 and latest_at is not None:
        if (now - latest_at).total_seconds() < min_interval:
            return {"ok": False, "reason": "too_soon"}

    return {"ok": True, "reason": "ok"}
