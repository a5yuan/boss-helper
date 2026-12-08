"""SMTP 发送与发送记录（ADR-0009 第 3 节）。

约束：
- **失败不自动重试**：重试最容易触发风控，一次失败就是一次失败，由人决定要不要再发。
- 附件只带 1 个简历 PDF，视频一律拒发、走正文链接。
- 错误翻译成一句中文，原文放 ``detail``；不打印密码，不把 ``cfg`` 整体写进异常。
- 发送记录写 ``output/email_sent.jsonl``，写失败只记 tracer，绝不拖垮发送。

本模块只做发送，不做闸门判断（``guard.check_send`` 由调用方先跑）。
"""

import json
import os
import smtplib
import socket
import ssl
import threading
import time
from datetime import datetime
from email.message import EmailMessage
from email.utils import make_msgid

from src.config import output_base_dir
from src.email.compose import VIDEO_EXTS

# 视频扩展名的唯一来源是 compose.VIDEO_EXTS：视频附件拉高垃圾邮件评分（ADR-0009）

SENT_LOG_NAME = "email_sent.jsonl"

# 发送记录可能被 CLI 与后台线程同时写，进程内串行化避免两行交叉
_WRITE_LOCK = threading.Lock()


def sent_log_path() -> str:
    """发送记录文件路径。每次现算，测试可 patch。"""
    return os.path.join(output_base_dir(), SENT_LOG_NAME)


def _log(fn: str, msg: str, data: dict | None = None) -> None:
    """发送记录写失败的唯一去处：tracer。tracer 自己也挂了就放弃。"""
    try:
        from server.tracer import tracer
        tracer.internal(f"sender.py:{fn}", msg, data or {}, scope="email")
    except Exception:
        pass


def _fail(reason: str, category: str, error: str, detail: str = "") -> dict:
    return {"ok": False, "reason": reason, "error": error,
            "category": category, "detail": detail}


def _basename(path: str) -> str:
    name = str(path or "").replace("\\", "/").rstrip("/")
    return name.rsplit("/", 1)[-1]


def _attachment_paths(draft: dict) -> list[str]:
    raw = draft.get("attachments")
    if not isinstance(raw, list):
        return []
    return [str(item).strip() for item in raw
            if isinstance(item, str) and item.strip()]


def _check_draft(draft: dict, cfg: dict) -> dict | None:
    """发信前的本地校验。通过返回 None，否则返回失败 dict。"""
    if not str(cfg.get("host") or "").strip() \
            or not str(cfg.get("user") or "").strip() \
            or not str(cfg.get("password") or ""):
        return _fail("config_missing", "credential",
                     "SMTP 配置不完整：host、user、password 都要填好"
                     "（python -m src.email config show 可查看）")
    to = str(draft.get("to") or "").strip()
    if not to:
        return _fail("no_recipient", "draft", "收件邮箱为空，拒绝发送")
    if not str(draft.get("subject") or "").strip() \
            or not str(draft.get("body") or "").strip():
        return _fail("draft_invalid", "draft", "邮件主题或正文为空，拒绝发送")

    pdfs: list[str] = []
    for path in _attachment_paths(draft):
        ext = os.path.splitext(path)[1].lower()
        if ext in VIDEO_EXTS:
            return _fail(
                "video_attachment", "draft",
                "附件是视频，拒绝发送：视频附件会拉高垃圾邮件评分，"
                "演示内容请走正文链接（ADR-0009）",
                _basename(path),
            )
        if ext != ".pdf":
            return _fail("attachment_not_pdf", "draft",
                         f"附件 {_basename(path)} 不是 PDF，拒绝发送：邮件只带一个简历 PDF")
        if not os.path.isfile(path):
            return _fail("attachment_missing", "draft",
                         f"附件文件不存在，拒绝发送：{path}")
        pdfs.append(path)
    if len(pdfs) > 1:
        # ADR-0009：附件只带 1 个 PDF，多余的会让邮件更可疑
        return _fail("draft_invalid", "draft", "附件超过一个 PDF，拒绝发送：邮件只带一份简历")
    return None


def _connect(cfg: dict, timeout: float):
    """按 cfg 选连接方式：465 走 SMTP_SSL，其它端口用 STARTTLS，或裸 SMTP。"""
    host = str(cfg.get("host") or "").strip()
    port = int(cfg.get("port") or 465)
    context = ssl.create_default_context()
    if cfg.get("use_tls", True):
        if port == 465:
            return smtplib.SMTP_SSL(host, port, timeout=timeout, context=context)
        client = smtplib.SMTP(host, port, timeout=timeout)
        client.starttls(context=context)
        return client
    return smtplib.SMTP(host, port, timeout=timeout)


def _build_message(draft: dict, cfg: dict) -> tuple[EmailMessage, str]:
    """拼一封纯文本邮件；附件只加 PDF。返回 (消息, Message-ID)。"""
    msg = EmailMessage()
    message_id = make_msgid()
    user = str(cfg.get("user") or "").strip()
    msg["To"] = str(draft.get("to") or "").strip()
    if user:
        msg["From"] = user
    msg["Subject"] = str(draft.get("subject") or "").strip()
    msg["Message-ID"] = message_id
    msg.set_content(str(draft.get("body") or ""))

    for path in _attachment_paths(draft):
        with open(path, "rb") as f:
            msg.add_attachment(f.read(), maintype="application", subtype="pdf",
                               filename=_basename(path))
    return msg, message_id


def send_mail(draft: dict, cfg: dict, timeout: float = 30) -> dict:
    """发一封邮件。**失败不自动重试**（ADR-0009 第 3 节）。

    成功返回 ``{"ok": True, "message_id": "...", "elapsed": 1.2}``；失败返回
    ``{"ok": False, "reason", "error", "category", "detail"}``，``error`` 一定是
    一句中文，``detail`` 才是原始异常文本（可空）。``category`` 给界面分流：
    ``credential`` / ``draft`` / ``network`` / ``recipient`` / ``unknown``。
    """
    draft = draft if isinstance(draft, dict) else {}
    cfg = cfg if isinstance(cfg, dict) else {}

    invalid = _check_draft(draft, cfg)
    if invalid is not None:
        return invalid

    try:
        msg, message_id = _build_message(draft, cfg)
    except OSError as exc:
        return _fail("attachment_missing", "draft", "附件读取失败，拒绝发送", str(exc))

    started = time.monotonic()
    client = None
    try:
        client = _connect(cfg, timeout)
        client.login(str(cfg.get("user") or "").strip(), str(cfg.get("password") or ""))
        refused = client.send_message(msg)
        if refused:
            return _fail("recipient_refused", "recipient",
                         "收件人被服务器拒收，这封信没有发出去",
                         json.dumps(refused, ensure_ascii=False, default=str))
        return {"ok": True, "message_id": message_id,
                "elapsed": round(time.monotonic() - started, 2)}
    except smtplib.SMTPAuthenticationError as exc:
        return _fail("auth_failed", "credential",
                     "SMTP 登录失败：授权码无效或邮箱没有开启 SMTP 服务", str(exc))
    except smtplib.SMTPRecipientsRefused as exc:
        return _fail("recipient_refused", "recipient",
                     "收件人被服务器拒收，这封信没有发出去", str(exc))
    except (smtplib.SMTPConnectError, smtplib.SMTPServerDisconnected,
            smtplib.SMTPException) as exc:
        return _fail("network_error", "network",
                     "连接 SMTP 服务器失败，稍后手动重试", str(exc))
    except (socket.timeout, TimeoutError, OSError) as exc:
        # socket.gaierror 是 OSError 子类，DNS 失败也落这里
        return _fail("network_error", "network",
                     "连接 SMTP 服务器失败，稍后手动重试", str(exc))
    except Exception as exc:  # noqa: BLE001 - 发信边界，兜底不让异常漏给调用方
        return _fail("unknown_error", "unknown", "发送失败：未知错误",
                     f"{type(exc).__name__}: {exc}")
    finally:
        if client is not None:
            try:
                client.quit()
            except Exception:  # 关连接对下游不可见（ADR-0008 第一类）
                pass


def record_sent(draft: dict, result: dict, now: datetime | None = None) -> None:
    """追加一行发送记录。写失败不抛，走 tracer。

    失败的行也写：排查「为什么这封没发出去」要靠它。``check_send`` 只把
    ``ok`` 为真的行算作「发过」；``category`` 让闸门区分永久失败（recipient）
    和临时失败（network / unknown）。
    """
    draft = draft if isinstance(draft, dict) else {}
    result = result if isinstance(result, dict) else {}
    row = {
        "at": (now or datetime.now()).isoformat(timespec="seconds"),
        "to": str(draft.get("to") or "").strip(),
        "subject": str(draft.get("subject") or "").strip(),
        "ok": bool(result.get("ok")),
        "reason": str(result.get("reason") or ("ok" if result.get("ok") else "")),
        "category": str(result.get("category") or ""),
        "message_id": str(result.get("message_id") or ""),
    }
    try:
        line = json.dumps(row, ensure_ascii=False)
    except Exception as exc:  # noqa: BLE001
        _log("record_sent", "发送记录序列化失败", {"exc": str(exc)})
        return
    try:
        path = sent_log_path()
        with _WRITE_LOCK:
            os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
            with open(path, "a", encoding="utf-8") as f:
                f.write(line + "\n")
    except Exception as exc:  # noqa: BLE001
        _log("record_sent", "发送记录写入失败（已忽略）", {"exc": str(exc)})


def load_history(path: str | None = None) -> list[dict]:
    """读发送记录。坏行 / 非 dict 行跳过，文件不存在返回 []。"""
    target = path or sent_log_path()
    rows: list[dict] = []
    bad = 0
    try:
        with open(target, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    rec = json.loads(line)
                except Exception:  # noqa: BLE001
                    bad += 1
                    continue
                if not isinstance(rec, dict):
                    bad += 1
                    continue
                rows.append(rec)
    except FileNotFoundError:
        return []
    except Exception as exc:  # noqa: BLE001
        _log("load_history", "发送记录读取失败", {"path": target, "exc": str(exc)})
        return rows
    if bad:
        _log("load_history", "发送记录里有坏行，已跳过", {"path": target, "bad": bad})
    return rows
