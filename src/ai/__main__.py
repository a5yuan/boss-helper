"""CLI：python -m src.ai <screen|dispatch|ping|apply-check|config>

    screen       读 jobs_*.json → 调模型打分 → 写 ai_plan_*.json（不碰浏览器）
    dispatch     读 ai_plan_*.json → 逐条点沟通 + 填招呼语 → 跳聊天页（只填不发）
    apply-check  只读体检投递前置条件，不点任何按钮
    ping         验证模型通道
    config       查看 / 写入 / 清除 AI 凭据（加密存储，show 不打印密钥）
"""
import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

from src.ai.pipeline import (
    AI_CONFIG_MISSING,
    AIConfigMissing,
    apply_outcomes,
    build_plan,
    load_plan,
    plan_path_for,
    save_plan,
)
from src.config import load_ai_config
from src.utils import secrets_store


def _print_config_missing() -> int:
    """未配置 AI 时的统一出口：一句中文提示，不吐 traceback。"""
    print(f"[-] {AI_CONFIG_MISSING}")
    print("    采集结果不受影响，可以直接去设置里填好再回来。")
    return 1


def _print_table(items):
    print(f"\n{'#':>2} {'分':>3} {'判定':<5} {'状态':<8} 标题 | 公司 | 薪资")
    print("-" * 78)
    for it in items:
        print(f"{it['index']:>2} {it['score']:>3} {it['verdict']:<5} {it['status']:<8} "
              f"{(it.get('resume') or '')[:12]:<12} "
              f"{(it['title'] or '?')[:20]:<20} | {(it['company'] or '')[:12]:<12} | {it['salary']}")


def cmd_ping(_args):
    cfg = load_ai_config()
    print(f"base_url: {cfg['base_url'] or '(未配置)'}")
    print(f"model:    {cfg['model'] or '(未配置)'}")
    print(f"api_key:  {'已配置' if cfg['api_key'] else '(空)'}")
    if not cfg["base_url"] or not cfg["model"]:
        return _print_config_missing()
    from src.ai.client import AuthError, LLMClient, RateLimitError
    client = LLMClient.from_config()
    try:
        reply = client.chat([{"role": "user", "content": "只回复两个字：收到"}], max_tokens=20)
    except AuthError as exc:
        print(f"[-] 密钥无效或无权访问，请在设置里换一把 key。{exc}")
        return 1
    except RateLimitError as exc:
        print(f"[-] 模型服务暂时不可用（已重试仍失败），稍后再试。{exc}")
        return 1
    print(f"回复: {reply.strip()[:40]}")
    return 0


def _print_exclusions(items):
    hits = [it for it in items if it.get("excluded_by")]
    if not hits:
        return
    print(f"\n预筛排除 {len(hits)} 条：")
    for it in hits:
        print(f"  - {it['title']} | {it['excluded_by']} | {it.get('exclude_snippet', '')}")


def cmd_screen(args):
    try:
        plan = build_plan(args.file, limit=args.limit, min_score=args.min_score,
                          force=args.force, on_event=print, resume_path=args.resume)
    except AIConfigMissing:
        return _print_config_missing()
    _print_table(plan["items"])
    _print_exclusions(plan["items"])
    s = plan["summary"]
    print(f"\n计划: {s['planned']} 条可投 / {s['skipped']} 条跳过"
          f"（其中预筛 {s.get('excluded', 0)} 条）/ 共 {s['total']} 条")
    print(f"文件: {plan_path_for(args.file)}")


def cmd_dispatch(args):
    from src.ai.dispatch import dispatch
    plan = load_plan(args.plan)
    items = [it for it in plan["items"]
             if it.get("status") == "planned" and it.get("dispatch") != "done"]
    done_before = sum(1 for it in plan["items"] if it.get("dispatch") == "done")
    if done_before:
        print(f"（跳过已执行过的 {done_before} 条）")
    if args.max:
        items = items[:args.max]
    if not items:
        print("计划里没有 planned 状态的岗位")
        return 1

    gap = (args.gap_min, args.gap_max)
    if args.dry:
        print(f"[dry] 将执行 {len(items)} 条，间隔 {gap[0]}~{gap[1]}s")
        dispatch(items, gap=gap, on_event=print, dry=True)
        print("[dry] 未连接浏览器")
        return 0

    print(f"即将对 {len(items)} 条岗位点「立即沟通」并填招呼语（不会发送）。")
    print(f"条间间隔 {gap[0]}~{gap[1]}s，预计 {int(len(items) * (sum(gap) / 2 + 6) / 60)} 分钟。")
    if not args.yes:
        ans = input("继续? [y/N] ").strip().lower()
        if ans not in ("y", "yes"):
            print("已取消")
            return 0

    stats = dispatch(items, browser_type=args.browser, gap=gap, on_event=print,
                     interactive=args.interactive, wait_open=args.wait_open,
                     force_refill=args.force_refill)
    print(f"\n完成: 成功 {stats['ok']} / 失败 {stats['failed']} / 跳过 {stats['skipped']}")
    # 回写执行状态与时间，否则重跑会把同一批人再点一遍
    apply_outcomes(plan, stats)
    save_plan(plan, args.plan)

    print(f"计划已回写: {args.plan}")

    return 0 if stats["failed"] == 0 else 2


_SOURCE_HINTS = {
    "env": "来自环境变量 BOSS_AI_*，界面上不可修改",
    "secrets": "来自加密存储 secrets.dat（DPAPI，只有本机本账户能解）",
    "file": "来自 config.yaml（明文），可用 config set 迁移到加密存储",
    "none": "三层都没有配置，AI 环节会被跳过（采集不受影响）",
}


def cmd_config_show(_args):
    """打印当前生效的 AI 配置。**永远不打印密钥本身**，只说有没有配。"""
    cfg = load_ai_config()
    path = secrets_store.secrets_path()
    exists = os.path.exists(path)
    print(f"provider: {cfg['provider'] or '(未配置)'}")
    print(f"base_url: {cfg['base_url'] or '(未配置)'}")
    print(f"model: {cfg['model'] or '(未配置)'}")
    print(f"api_key: {'已配置' if cfg['api_key'] else '未配置'}")
    print(f"source: {cfg['source']}")
    print(f"ack_privacy: {'已勾选' if cfg['ack_privacy'] else '未勾选'}")
    print(f"secrets 文件: {path}（{'存在' if exists else '不存在'}）")
    hint = _SOURCE_HINTS.get(cfg["source"])
    if hint:
        print(f"说明: {hint}")
    return 0


def cmd_config_set(args):
    """把凭据写进加密存储。只覆盖给了值的字段，没给的保持原样。"""
    changes = {
        "provider": args.provider,
        "base_url": args.base_url,
        "api_key": args.api_key,
        "model": args.model,
    }
    if args.ack_privacy:
        changes["ack_privacy"] = True
    if all(changes[k] is None for k in ("provider", "base_url", "api_key", "model")):
        print("缺参数：至少给一个 --base-url / --api-key / --model / --provider")
        print("例如: python -m src.ai config set --base-url https://api.deepseek.com/v1 "
              "--api-key sk-xxx --model deepseek-chat")
        return 1
    base_url = (args.base_url or "").strip()
    if base_url and not base_url.startswith(("http://", "https://")):
        print(f"[-] --base-url 要以 http:// 或 https:// 开头，收到的是 {base_url}")
        return 1
    try:
        secrets_store.update_secrets(changes)
    except Exception as exc:  # 磁盘不可写 / DPAPI 不可用，给中文提示而不是 traceback
        print(f"[-] 写入加密存储失败：{exc}")
        return 1
    cfg = load_ai_config()
    print(f"[+] 已写入加密存储: {secrets_store.secrets_path()}")
    print(f"    当前生效来源: {cfg['source']}")
    if base_url.endswith("/chat/completions"):
        print("    注意: base_url 末尾不要带 /chat/completions，client.py 会自己拼，带了会 404")
    if cfg["source"] != "secrets":
        print("    注意: 环境变量优先级更高，这次写入暂时不会生效")
    return 0


def cmd_config_clear(_args):
    """删除加密存储，回到下一层配置。"""
    try:
        secrets_store.clear_secrets()
    except Exception as exc:
        print(f"[-] 删除加密存储失败：{exc}")
        return 1
    cfg = load_ai_config()
    print("[+] 已删除加密存储")
    print(f"    当前生效来源: {cfg['source']}")
    return 0


def cmd_apply_check(args):
    """只读：连浏览器、读投递状态与按钮，不点击。"""
    from src.ai.apply import connect, readiness
    try:
        bm, adapter = connect(args.site, args.browser)
    except RuntimeError as exc:
        print(f"[-] {exc}")
        return 1
    try:
        result = readiness(adapter, args.job_id)
    finally:
        bm.disconnect()
    print(json.dumps(result, ensure_ascii=False, indent=2))
    if result["ok"]:
        print("\n[+] 前置条件齐了（仍未投递，要真投需要另开执行入口）")
        return 0
    print("\n[!] 还差：" + "；".join(result.get("missing") or []))
    return 1


def main():
    ap = argparse.ArgumentParser(prog="python -m src.ai", description="BOSS-Helper AI 筛选与招呼语")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("ping", help="验证模型通道")
    p.set_defaults(fn=cmd_ping)

    p = sub.add_parser("screen", help="筛岗 + 生成招呼语，不碰浏览器")
    p.add_argument("--file", required=True, help="output/jobs_*.json")
    p.add_argument("--limit", type=int, default=None, help="只处理前 N 条")
    p.add_argument("--min-score", type=int, default=None, help="低于该分不投（默认取 config）")
    p.add_argument("--force", action="store_true", help="忽略缓存重新分析")
    p.add_argument("--resume", default=None, help="简历文件路径（默认取 config ai.resume_path）")
    p.set_defaults(fn=cmd_screen)

    p = sub.add_parser("dispatch", help="执行计划：点沟通 + 填招呼语")
    p.add_argument("--plan", required=True, help="output/ai_plan_*.json")
    p.add_argument("--max", type=int, default=None, help="本次最多执行几条")
    p.add_argument("--gap-min", type=float, default=8.0)
    p.add_argument("--gap-max", type=float, default=15.0)
    p.add_argument("--dry", action="store_true", help="只打印，不连浏览器")
    p.add_argument("--yes", action="store_true", help="跳过确认")
    p.add_argument("--force-refill", action="store_true",
                   help="跳过「已联系过」过滤，重新填一遍（只用于补回草稿，不会再发消息）")
    p.add_argument("-b", "--browser", default="chrome", choices=["chrome", "edge"],
                   help="采集用的浏览器，默认 chrome；连不上会自动试另一个")
    p.add_argument("--interactive", action="store_true",
                   help="会话列表点不开时，转人工点会话，脚本等着填")
    p.add_argument("--wait-open", type=float, default=90.0,
                   help="交互模式下每条等待人工打开会话的秒数")
    p.set_defaults(fn=cmd_dispatch)

    p = sub.add_parser("apply-check", help="只读体检投递前置条件（不点按钮）")
    p.add_argument("--site", required=True, help="平台名，如 zhaopin")
    p.add_argument("--job-id", required=True, help="岗位 ID（智联为 number）")
    p.add_argument("-b", "--browser", default="chrome", choices=["chrome", "edge"])
    p.set_defaults(fn=cmd_apply_check)

    p = sub.add_parser("config", help="查看 / 写入 / 清除 AI 凭据（加密存储）")
    csub = p.add_subparsers(dest="config_cmd")

    c = csub.add_parser("show", help="查看当前生效的配置（不打印密钥）")
    c.set_defaults(fn=cmd_config_show)

    c = csub.add_parser("set", help="写入加密存储（只覆盖给了值的字段）")
    c.add_argument("--provider", default=None, help="服务商标识，如 deepseek")
    c.add_argument("--base-url", default=None, help="服务地址，如 https://api.deepseek.com/v1")
    c.add_argument("--api-key", default=None, help="API 密钥（写入后不回显）")
    c.add_argument("--model", default=None, help="模型名，如 deepseek-chat")
    c.add_argument("--ack-privacy", action="store_true",
                   help="记录已确认「简历摘要会发送给所配服务商」")
    c.set_defaults(fn=cmd_config_set)

    c = csub.add_parser("clear", help="删除加密存储，回到下一层配置")
    c.set_defaults(fn=cmd_config_clear)

    args = ap.parse_args()
    if args.cmd == "config" and not args.config_cmd:
        print("缺子命令：python -m src.ai config show|set|clear")
        sys.exit(1)
    try:
        rc = args.fn(args)
    except AIConfigMissing:
        # 兜底：任何子命令走到「没配 AI」都只打一句中文提示，不吐 traceback
        rc = _print_config_missing()
    sys.exit(rc or 0)


if __name__ == "__main__":
    main()
