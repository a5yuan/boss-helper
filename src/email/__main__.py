"""CLI：python -m src.email <check|send|config>

    check   读草稿 JSON → 跑发送闸门 → 打印 JSON（ok 退出 0，拒绝退出 2）
    send    读草稿 JSON → 闸门 → 人工确认 → 发送 → 写发送记录
    config  查看 / 写入 SMTP 凭据（加密存储，show 不打印密码）

自测入口，不供前端调用。发送约束见 docs/adr/0009-xiaohongshu-email-channel.md
第 3 节：失败不自动重试，密码永不打印。
"""
import argparse
import json
import os
import sys
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

from src.config import load_email_config
from src.email.guard import check_send
from src.email.sender import load_history, record_sent, send_mail, sent_log_path
from src.utils import secrets_store


def _load_draft(path: str) -> dict | None:
    """读草稿 JSON。读不到 / 不是对象都打一句中文提示并返回 None。"""
    try:
        with open(path, "r", encoding="utf-8") as f:
            draft = json.load(f)
    except FileNotFoundError:
        print(f"[-] 找不到草稿文件：{path}")
        return None
    except (OSError, ValueError) as exc:
        print(f"[-] 草稿文件读不了：{exc}")
        return None
    if not isinstance(draft, dict):
        print(f"[-] 草稿文件必须是一个 JSON 对象：{path}")
        return None
    return draft


def _gate(draft: dict) -> dict:
    cfg = load_email_config()
    return check_send(draft, load_history(), cfg, datetime.now())


def cmd_check(args):
    draft = _load_draft(args.draft)
    if draft is None:
        return 1
    result = _gate(draft)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result.get("ok") else 2


def cmd_send(args):
    draft = _load_draft(args.draft)
    if draft is None:
        return 1

    gate = _gate(draft)
    if not gate.get("ok"):
        print(f"[-] 发送闸门拒绝：{gate.get('reason')}")
        return 2

    cfg = load_email_config()
    to = str(draft.get("to") or "").strip()
    print(f"即将发送到 {to}，主题「{str(draft.get('subject') or '').strip()}」。")
    print("失败不会自动重试（ADR-0009）。")
    if not args.yes:
        ans = input("继续? [y/N] ").strip().lower()
        if ans not in ("y", "yes"):
            print("已取消")
            return 0

    result = send_mail(draft, cfg)
    # 成功失败都写：排查「为什么这封没发出去」靠它
    record_sent(draft, result)
    if result.get("ok"):
        print(f"[+] 已发送，message_id: {result.get('message_id')}")
        print(f"    耗时 {result.get('elapsed')}s，记录: {sent_log_path()}")
        return 0
    print(f"[-] {result.get('error') or '发送失败'}")
    if result.get("detail"):
        print(f"    详情: {result['detail']}")
    print(f"    分类: {result.get('category')}，原因: {result.get('reason')}")
    return 2


_SOURCE_HINTS = {
    "env": "来自环境变量 BOSS_SMTP_*，界面上不可修改",
    "secrets": "来自加密存储 secrets.dat（DPAPI，只有本机本账户能解）",
    "file": "来自 config.yaml（明文），可用 config set 迁移到加密存储",
    "none": "三层都没有配置，发送会被拒绝（采集不受影响）",
}


def cmd_config_show(_args):
    """打印当前生效的 SMTP 配置。**永远不打印密码本身**，只说有没有配。"""
    cfg = load_email_config()
    path = secrets_store.secrets_path()
    exists = os.path.exists(path)
    print(f"source:      {cfg['source']}")
    print(f"host:        {cfg['host'] or '(未配置)'}")
    print(f"port:        {cfg['port']}")
    print(f"user:        {cfg['user'] or '(未配置)'}")
    print(f"use_tls:     {'开' if cfg['use_tls'] else '关'}")
    print(f"sender_name: {cfg['sender_name'] or '(未配置)'}")
    print(f"daily_limit: {cfg['daily_limit']}")
    print(f"min_interval:{cfg['min_interval']}s")
    print(f"password:    {'已配置' if cfg['password'] else '未配置'}")
    print(f"secrets 文件: {path}（{'存在' if exists else '不存在'}）")
    hint = _SOURCE_HINTS.get(cfg["source"])
    if hint:
        print(f"说明: {hint}")
    return 0


def _parse_bool(value: str) -> bool:
    text = str(value).strip().lower()
    if text in ("1", "true", "yes", "on"):
        return True
    if text in ("0", "false", "no", "off"):
        return False
    raise argparse.ArgumentTypeError("要 on/off（或 true/false）")


def cmd_config_set(args):
    """把 SMTP 凭据写进加密存储。只覆盖给了值的字段，没给的保持原样。"""
    changes = {
        "host": args.host,
        "port": args.port,
        "user": args.user,
        "password": args.password,
        "use_tls": args.use_tls,
        "sender_name": args.sender_name,
    }
    if all(value is None for value in changes.values()):
        print("缺参数：至少给一个 --host / --port / --user / --password / "
              "--use-tls / --sender-name")
        print("例如: python -m src.email config set --host smtp.qq.com --port 465 "
              "--user me@qq.com --password 授权码")
        return 1
    try:
        secrets_store.update_secrets({"smtp": changes})
    except Exception as exc:  # 磁盘不可写 / DPAPI 不可用，给中文提示而不是 traceback
        print(f"[-] 写入加密存储失败：{exc}")
        return 1
    cfg = load_email_config()
    print(f"[+] 已写入加密存储: {secrets_store.secrets_path()}")
    print(f"    当前生效来源: {cfg['source']}")
    if cfg["source"] != "secrets":
        print("    注意: 环境变量优先级更高，这次写入暂不生效")
    return 0


def cmd_reply(args) -> int:
    """记一条 HR 回复：更新岗位状态 + 追加事件流。"""
    from src.email.replies import ReplyError, record_reply

    try:
        out = record_reply(args.to, args.kind, args.note or "", args.platform)
    except ReplyError as exc:
        print(f"[-] {exc}")
        return 2
    print(f"[+] {out['to']} → {out['label']}，命中 {out['jobs']} 个岗位")
    print(f"    数据文件: {out['file']}")
    return 0


def cmd_replies(args) -> int:
    """列出已记录的回复。"""
    import json
    import os

    from src.config import get_config
    from src.email.replies import REPLY_KINDS

    out_dir = get_config("chrome", platform=args.platform or None)["output_dir"]
    path = os.path.join(out_dir, "email_replies.jsonl")
    if not os.path.exists(path):
        print("还没有回复记录。")
        return 0
    with open(path, "r", encoding="utf-8") as f:
        rows = [json.loads(line) for line in f if line.strip()]
    for row in rows:
        note = f"  {row['note']}" if row.get("note") else ""
        print(f"  {row.get('at', '')[:16]}  {row.get('to', ''):<24} {row.get('label', '')}{note}")
    print()
    print(f"共 {len(rows)} 条。可选类型: {', '.join(REPLY_KINDS)}")
    return 0


def main():
    ap = argparse.ArgumentParser(prog="python -m src.email", description="邮件通道自测入口")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("check", help="跑发送闸门，不发送")
    p.add_argument("--draft", required=True, help="草稿 JSON 路径")
    p.set_defaults(fn=cmd_check)

    p = sub.add_parser("send", help="闸门 + 人工确认后发送一封")
    p.add_argument("--draft", required=True, help="草稿 JSON 路径")
    p.add_argument("--yes", action="store_true", help="跳过确认")
    p.set_defaults(fn=cmd_send)

    p = sub.add_parser("reply", help="记一条 HR 回复（面试邀约 / 拒绝 / 补充信息）")
    p.add_argument("--to", required=True, help="回信的 HR 邮箱")
    p.add_argument("--kind", required=True, help="interview / reject / info / auto")
    p.add_argument("--note", default="", help="备注，比如面试时间")
    p.add_argument("--platform", default="xhs", help="平台，默认 xhs")
    p.set_defaults(fn=cmd_reply)

    p = sub.add_parser("replies", help="列出已记录的回复")
    p.add_argument("--platform", default="xhs", help="平台，默认 xhs")
    p.set_defaults(fn=cmd_replies)

    p = sub.add_parser("config", help="查看 / 写入 SMTP 凭据（加密存储）")
    csub = p.add_subparsers(dest="config_cmd")

    c = csub.add_parser("show", help="查看当前生效的配置（不打印密码）")
    c.set_defaults(fn=cmd_config_show)

    c = csub.add_parser("set", help="写入加密存储（只覆盖给了值的字段）")
    c.add_argument("--host", default=None, help="SMTP 服务器，如 smtp.qq.com")
    c.add_argument("--port", type=int, default=None, help="端口，默认 465")
    c.add_argument("--user", default=None, help="登录邮箱")
    c.add_argument("--password", default=None, help="授权码（写入后不回显）")
    c.add_argument("--use-tls", type=_parse_bool, default=None, help="on/off，默认 on")
    c.add_argument("--sender-name", default=None, help="发件人显示名")
    c.set_defaults(fn=cmd_config_set)

    args = ap.parse_args()
    if args.cmd == "config" and not args.config_cmd:
        print("缺子命令：python -m src.email config show|set")
        sys.exit(1)
    sys.exit(args.fn(args) or 0)


if __name__ == "__main__":
    main()
