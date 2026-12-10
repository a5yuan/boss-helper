"""计划编排：把采集结果变成一份 ai_plan_*.json。

plan 是 dispatch 的唯一输入——人不改计划，就不执行。
"""
import hashlib
import json
import os
from datetime import datetime

from src.ai.client import LLMClient
from src.ai.exclude import check_job, exclusion_result
from src.ai.prompts import prompt_fingerprint
from src.ai.resume import ResumeError, ResumeLibrary, load_resume
from src.ai.screen import channel_for_job, channel_for_platform, screen_jobs
from src.config import load_ai_config, platform_of_output_file
from src.storage import events


class PlanError(Exception):
    pass


# 没配 AI 时统一用这一句：配置有三层（设置页 / 环境变量 / config.yaml），
# 指死某一层会把走界面或环境变量的人带到错的地方。
AI_CONFIG_MISSING = ("未配置 AI：请在设置里填写 Base URL 和模型"
                     "（也可用环境变量 BOSS_AI_BASE_URL / BOSS_AI_API_KEY）")


class AIConfigMissing(PlanError):
    """AI 凭据 / 模型没配。

    与 ``AuthError`` 的区别：这不是错误，是还没开始配置。重试无意义，
    但采集本身仍然有效，调用方应当静默降级成「只采集不筛选」。
    """


__all__ = [
    "AI_CONFIG_MISSING",
    "AIConfigMissing",
    "PlanError",
    "apply_outcomes",
    "build_plan",
    "carry_dispatch",
    "decide_status",
    "load_jobs",
    "load_plan",
    "plan_path_for",
    "save_plan",
]


def load_jobs(path: str) -> list:
    if not os.path.exists(path):
        raise PlanError(f"采集文件不存在: {path}")
    with open(path, "r", encoding="utf-8") as f:
        jobs = json.load(f)
    if not isinstance(jobs, list):
        raise PlanError(f"{path} 不是 jobs 数组")
    return jobs


def plan_path_for(source_path: str) -> str:
    """jobs_2026-11-17_RAG_杭州.json → 同目录的 ai_plan_2026-11-17_RAG_杭州.json"""
    out_dir = os.path.dirname(os.path.abspath(source_path))
    name = os.path.basename(source_path)
    stem = name[len("jobs_"):] if name.startswith("jobs_") else name
    if stem.endswith(".json"):
        stem = stem[:-5]
    return os.path.join(out_dir, f"ai_plan_{stem}.json")


def decide_status(verdict: str, score: int, greeting: str, min_score: int) -> str:
    """计划里一条岗位的处置：只有判定不跳过、分数够、且招呼语非空才进 planned。"""
    if verdict == "skip" or score < min_score or not (greeting or "").strip():
        return "skip"
    return "planned"


def apply_outcomes(plan: dict, stats: dict) -> int:
    """把 dispatch 的执行结果合并回计划，返回更新的条数。

    CLI、HTTP 接口、采集后自动钩子三条路径都用这一份，避免各写一遍然后漏掉。
    """
    by_eid = {o.get("eid"): o for o in (stats or {}).get("outcomes", []) if o.get("eid")}
    n = 0
    for it in plan.get("items", []):
        o = by_eid.get(it.get("encrypt_job_id"))
        if not o:
            continue
        it["dispatch"] = "done" if o.get("ok") else "failed"
        it["dispatch_at"] = o.get("at") or ""
        if o.get("reason"):
            it["dispatch_note"] = o["reason"][:120]
        n += 1
    return n


def carry_dispatch(old: dict | None, new: dict) -> dict:
    """把旧计划里的执行记录带到新条目上。

    重新筛选会重建整个 items，如果不显式搬过来，dispatch / dispatch_at 就丢了，
    结果是把已经联系过的人再点一遍。
    """
    old = old or {}
    for key in ("dispatch", "dispatch_at", "dispatch_note"):
        if old.get(key):
            new[key] = old[key]
    return new


def _resume_hash(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:12]


def usable_resumes(ai_cfg: dict, log=None) -> list:
    """挑出路径真实存在的简历条目；失效的记日志并跳过。

    路径被挪走 / 删掉（用户整理简历目录）时不能静默按空简历筛：那样每条岗位
    都会判成 skip，而界面看到的只是「今天没什么合适的」。宁可整体报错。
    """
    entries = [e for e in (ai_cfg.get("resumes") or []) if e.get("path")]
    usable, missing = [], []
    for entry in entries:
        (usable if os.path.exists(entry["path"]) else missing).append(entry)
    if log:
        for entry in missing:
            log(f"[!] 简历「{entry.get('label') or entry['path']}」路径失效，已跳过: {entry['path']}")
    if entries and not usable:
        raise ResumeError(
            "简历库里的路径全部失效，请重新选择简历文件：\n"
            + "\n".join(f"  - {e.get('label') or ''} {e['path']}" for e in missing)
        )
    return usable


def _cache_hit(old: dict, source_path: str, resume_hash: str,
               prompt_hash: str, model: str) -> bool:
    """四者全等才复用旧计划：采集文件 + 简历指纹 + 提示词指纹 + 模型。

    少比任何一个，用户的改动就会「看起来没生效」——提示词和模型尤其难排查。
    """
    return (old.get("source_file") == os.path.basename(source_path)
            and old.get("resume_hash") == resume_hash
            and old.get("prompt_hash") == prompt_hash
            and old.get("model") == model)


def _split_cached(items: list):
    """旧计划拆两份：执行记录全量保留，模型判定只复用非预筛的。

    预筛结果不是模型判断，规则调整后必须重判；但 dispatch 记录要留着，
    否则规则放宽后重新变成 planned 的岗位可能被重复联系。
    """
    old_by_eid = {it.get("encrypt_job_id"): it for it in items if it.get("encrypt_job_id")}
    cached = {eid: it for eid, it in old_by_eid.items()
              if it.get("verdict") and not it.get("excluded_by")}
    return old_by_eid, cached


def build_plan(source_path: str, limit: int | None = None, min_score: int | None = None,
               force: bool = False, on_event=None, resume_path: str | None = None) -> dict:
    """读采集结果 → 逐条选简历 → 调模型 → 写 ai_plan_*.json。

    resume_path 给定时全部岗位共用这份简历；否则按 ai.resumes 的关键词路由。
    """
    log = on_event or (lambda msg: None)
    ai_cfg = load_ai_config()
    if not ai_cfg["base_url"] or not ai_cfg["model"]:
        raise AIConfigMissing(AI_CONFIG_MISSING)

    jobs = load_jobs(source_path)
    targets = jobs[:limit] if limit is not None else jobs
    min_score = ai_cfg["min_score"] if min_score is None else min_score
    out_path = plan_path_for(source_path)
    platform = platform_of_output_file(source_path) or ""
    # 渠道优先按采集文件所在平台决定：xhs 用 email 模板，其余用 chat。
    # 文件被挪出 output/{platform}/ 时路径推不出平台，这时看第一条岗位自带的
    # platform，避免小红书计划悄悄套用 chat 模板和它的缓存键。
    # 指纹因此随渠道变化，email 计划不会借到 chat 的缓存条目。
    channel = (channel_for_platform(platform) if platform
               else channel_for_job(jobs[0]) if jobs else "chat")
    prompt_hash = prompt_fingerprint(channel)
    model = ai_cfg["model"]

    # ---- 简历来源 ----
    if resume_path:
        single_text = load_resume(resume_path)
        resume_hash = _resume_hash(single_text)

        def resume_for(_job):
            return "自定义", single_text
        log("[*] 使用指定简历: " + os.path.basename(resume_path))
    else:
        # 路径失效的条目先剔除：拿空文本去筛只会把每条岗位都判成 skip
        usable = usable_resumes(ai_cfg, log)
        library = ResumeLibrary.from_config({**ai_cfg, "resumes": usable})
        resume_hash = library.digest()
        resume_for = library.pick
        log("[*] 简历库: " + " / ".join(library.labels()))

    # ---- 复用已有计划：采集文件 + 简历指纹 + 提示词指纹 + 模型，四者全等 ----
    old_items = {}
    cached = {}
    if os.path.exists(out_path) and not force:
        try:
            old = json.load(open(out_path, "r", encoding="utf-8"))
            if _cache_hit(old, source_path, resume_hash, prompt_hash, model):
                old_items, cached = _split_cached(old.get("items", []))
                log(f"[*] 读到旧计划 {len(cached)} 条")
            else:
                log("[*] 旧计划不复用（采集文件 / 简历 / 提示词 / 模型有变化），全部重算")
        except Exception:
            old_items = {}
            cached = {}

    # ---- 确定性预筛：线下面试 / 实习岗 / 非招聘帖不走模型 ----
    prefiltered = {}
    for i, job in enumerate(targets):
        hit = check_job(job)
        if hit:
            prefiltered[i] = exclusion_result(hit)
    if prefiltered:
        log(f"[*] 预筛排除 {len(prefiltered)} 条（不进模型）")
        for i, res in prefiltered.items():
            title = (targets[i].get("title") or "?")[:24]
            log(f"    - {title} | {res['skip_reason']}")

    # ---- 第二道招聘帖闸门（ADR-0012）----
    # 采集时已经拦过一轮，但存量文件（老版本采的 jobs_*.json）里还有求职者
    # 叙事。这里再判一次，保证复核页干净 —— 同一条规则，不是两套逻辑。
    if channel == "email":
        from src.xhs.recruit import classify

        noise = {}
        no_mail = {}
        for i, job in enumerate(targets):
            if i in prefiltered:
                continue
            verdict = classify(job.get("jd") or "", job.get("title") or "")
            if not verdict["is_recruiting"]:
                noise[i] = {
                    "verdict": "skip",
                    "score": 0,
                    "greeting": "",
                    "skip_reason": "非招聘帖：" + verdict["reason"],
                    "excluded_by": "recruit_gate",
                }
                continue
            # 2026-12-10 修订：没留邮箱的不进计划。采集层已经拦了，
            # 这里兜的是存量文件（老版本采的 jobs_*.json 里还有 dm/none 那批）。
            tier = job.get("contact_tier") or verdict.get("contact_tier")
            if tier != "email":
                no_mail[i] = {
                    "verdict": "skip",
                    "score": 0,
                    "greeting": "",
                    "skip_reason": "没有投递邮箱：" + (
                        "只写了私信/评论区" if tier == "dm" else "正文无联系方式"),
                    "excluded_by": "contact_gate",
                }
        if noise:
            prefiltered.update(noise)
            log(f"[*] 招聘帖闸门排除 {len(noise)} 条（存量里的求职者叙事）")
            for i in noise:
                title = (targets[i].get("title") or "?")[:24]
                log(f"    - {title} | {noise[i]['skip_reason']}")
        if no_mail:
            prefiltered.update(no_mail)
            log(f"[*] 无投递邮箱排除 {len(no_mail)} 条（存量里没有邮箱的笔记）")
            for i in no_mail:
                title = (targets[i].get("title") or "?")[:24]
                log(f"    - {title} | {no_mail[i]['skip_reason']}")

    # ---- 逐条定简历，决定哪些要重新分析 ----
    picked = {}
    pending = []
    for i, job in enumerate(targets):
        eid = job.get("encrypt_job_id") or ""
        label, text = resume_for(job)
        picked[i] = (label, text)
        if i in prefiltered:
            continue
        old = cached.get(eid)
        if old and old.get("resume") == label:
            continue
        pending.append((i, job))

    results = dict(prefiltered)
    if pending:
        client = LLMClient.from_config()
        client.platform = platform
        client.kind = "screen"
        log(f"[*] 待分析 {len(pending)} 条，模型 {ai_cfg['model']}")
        screened = screen_jobs(client, [job for _, job in pending], resume_for, limit=None,
                              concurrency=ai_cfg["concurrency"], on_event=log,
                              channel=channel)
        for (i, _job), res in zip(pending, screened):
            results[i] = res
    else:
        log("[*] 没有需要重新分析的岗位")

    items = []
    for idx, job in enumerate(targets, 1):
        eid = job.get("encrypt_job_id") or ""
        i = idx - 1
        label = picked.get(i, ("", ""))[0]
        res = results.get(i) or cached.get(eid) or {}
        verdict = res.get("verdict") or "skip"
        score = res.get("score") or 0
        greeting = res.get("greeting") or ""
        old_item = old_items.get(eid) or {}
        item = {
            "index": idx,
            "security_id": job.get("security_id") or "",
            "encrypt_job_id": eid,
            "title": job.get("title") or "",
            "company": job.get("company") or "",
            "salary": job.get("salary") or "",
            "location": job.get("location") or "",
            "resume": label,
            "score": score,
            "verdict": verdict,
            "reasons": res.get("reasons") or [],
            "gaps": res.get("gaps") or [],
            "greeting": greeting,
            "status": decide_status(verdict, score, greeting, min_score),
            "dispatch": "todo",
        }
        if res.get("skip_reason"):
            item["skip_reason"] = res["skip_reason"]
            item["excluded_by"] = res.get("excluded_by") or ""
            item["exclude_field"] = res.get("exclude_field") or ""
            item["exclude_snippet"] = res.get("exclude_snippet") or ""
        items.append(carry_dispatch(old_item, item))

    by_resume = {}
    for it in items:
        if it["status"] == "planned":
            by_resume[it["resume"]] = by_resume.get(it["resume"], 0) + 1

    plan = {
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "source_file": os.path.basename(source_path),
        "model": model,
        "channel": channel,
        "resume_hash": resume_hash,
        "prompt_hash": prompt_hash,
        "min_score": min_score,
        "summary": {
            "total": len(items),
            "planned": sum(1 for it in items if it["status"] == "planned"),
            "skipped": sum(1 for it in items if it["status"] == "skip"),
            "excluded": sum(1 for it in items if it.get("excluded_by")),
            "by_resume": by_resume,
        },
        "items": items,
    }
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(plan, f, ensure_ascii=False, indent=2)
    log(f"[+] 计划已写入 {out_path}")

    # 写一条 screen 事件。平台从计划所在目录反推，写失败不影响筛选收尾。
    platform = platform_of_output_file(out_path) or ""
    events.record("screen", platform, count=len(items),
                  planned=plan["summary"]["planned"], skipped=plan["summary"]["skipped"],
                  excluded=plan["summary"]["excluded"],
                  file=os.path.basename(out_path), ok=True)
    return plan


def save_plan(plan: dict, path: str) -> None:
    with open(path, "w", encoding="utf-8") as f:
        json.dump(plan, f, ensure_ascii=False, indent=2)


def load_plan(path: str) -> dict:
    if not os.path.exists(path):
        raise PlanError(f"计划文件不存在: {path}")
    with open(path, "r", encoding="utf-8") as f:
        plan = json.load(f)
    if not isinstance(plan.get("items"), list):
        raise PlanError(f"{path} 不是有效的计划文件")
    return plan
