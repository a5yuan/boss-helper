"""按简历给岗位打分、判定是否投递，并生成招呼语。

一轮筛选 = 每个岗位一次模型调用。串行太慢，所以用线程池并发，
但并发度受 ai.concurrency 限制（本地代理扛不住太高并发）。

提示词默认值在 ``src/ai/prompts.py``，这里只取生效版本（用户可在
``prompts/`` 下覆盖）。常量不在这里留副本——两份默认值迟早会走岔。
"""
from concurrent.futures import ThreadPoolExecutor, as_completed

from src.ai.client import AuthError, RateLimitError
from src.ai.prompts import load_prompts
from src.ai.resume import resume_digest

# 小红书笔记没有薪资 / 公司字段，投递走邮件（ADR-0009）。
EMAIL_PLATFORM = "xhs"
EMAIL_SOURCE = "xhs-note"


def channel_for_platform(platform: str | None) -> str:
    """平台名 → 渠道。``xhs`` 走 email，其余（含 None / 未知）走 chat。"""
    return "email" if (platform or "").strip().lower() == EMAIL_PLATFORM else "chat"


def channel_for_job(job: dict) -> str:
    """单条岗位 → 渠道。

    优先看适配器写进详情结果的 ``platform``；兼容只有 ``source`` 的
    旧采集文件（``xhs-note``）。缺字段或未知值都按 chat 处理。
    """
    if channel_for_platform(job.get("platform")) == "email":
        return "email"
    if (job.get("source") or "").strip().lower() == EMAIL_SOURCE:
        return "email"
    return "chat"


def _brief(job: dict, jd_limit: int = 1200, channel: str | None = None) -> dict:
    """模板填充字段。显式 channel 优先，否则按岗位自身推断。

    chat 分支必须与渠道化之前逐字段一致；email 分支把笔记里不存在的
    字段标成「未提供」，薪资的采集占位符「面议」也算缺失。
    """
    channel = channel_for_job(job) if channel is None else channel
    email = channel == "email"
    salary = job.get("salary") or ""
    if email and salary in ("", "面议"):
        salary = "未提供"
    return {
        "title": job.get("title") or "",
        # 笔记类岗位本来就没有公司字段，作者就是发布者；先用作者，再退「未提供」
        "company": (job.get("company") or job.get("author") or ""
                    or ("未提供" if email else "")),
        "stage": job.get("company_stage") or "",
        "scale": job.get("company_scale") or "",
        "industry": f" · {job['industry']}" if job.get("industry") else "",
        "salary": salary,
        "experience": job.get("experience") or ("未提供" if email else "不限"),
        "degree": job.get("degree") or ("未提供" if email else "不限"),
        "location": job.get("location") or "",
        "skills": "、".join(job.get("skills") or []) or "未标注",
        "welfare": "、".join((job.get("welfare") or [])[:8]) or "未标注",
        "intro": (job.get("company_intro") or "")[:300],
        "jd": (job.get("jd") or "")[:jd_limit],
    }


def _blank_result(reason: str) -> dict:
    return {"score": 0, "verdict": "skip", "reasons": [reason], "gaps": [], "greeting": ""}


def analyze_job(client, job: dict, resume_text: str, channel: str | None = None) -> dict:
    """单条岗位：一次模型调用，返回 score/verdict/reasons/gaps/greeting。

    channel 不传时按岗位自身推断；chat 岗位与渠道化之前完全一致。
    """
    if not (job.get("jd") or "").strip():
        return _blank_result("详情页没有 JD 正文（可能脱敏或未加载），无法判断，建议重新采集")

    channel = channel_for_job(job) if channel is None else channel
    brief = _brief(job, channel=channel)
    system, user_tmpl = load_prompts(channel)
    user = user_tmpl.format(resume=resume_digest(resume_text), **brief)
    data = client.chat_json([
        {"role": "system", "content": system},
        {"role": "user", "content": user},
    ], max_tokens=900)

    score = data.get("score")
    verdict = data.get("verdict")
    if not isinstance(score, (int, float)):
        score = 0
    score = max(0, min(100, int(score)))
    if verdict not in ("apply", "maybe", "skip"):
        verdict = "apply" if score >= 75 else ("maybe" if score >= 50 else "skip")
    return {
        "score": score,
        "verdict": verdict,
        "reasons": [str(x)[:120] for x in (data.get("reasons") or [])][:3],
        "gaps": [str(x)[:120] for x in (data.get("gaps") or [])][:2],
        "greeting": (data.get("greeting") or "").strip()[:400],
    }


def screen_jobs(client, jobs: list, resume_for, limit: int | None = None,
                concurrency: int = 4, on_event=None, channel: str | None = None) -> list:
    """并发筛选。

    resume_for(job) -> (label, 简历正文)：每个岗位可以用不同的简历，
    由调用方决定路由规则（见 ResumeLibrary.pick）。
    channel 传 None 时逐条按岗位推断，调用方也可整批指定。
    返回与 jobs 同序的结果列表，每项带 resume 字段。
    """
    targets = jobs[:limit] if limit else list(jobs)
    results = [None] * len(targets)
    done = 0

    def _run(idx_job):
        idx, job = idx_job
        try:
            label, text = resume_for(job)
            data = analyze_job(client, job, text, channel=channel)
            data["resume"] = label
            return idx, data, None
        except (AuthError, RateLimitError):
            # 这两类不是「这一条岗位的问题」：密钥错了或服务挂了，剩下的岗位
            # 只会重复同样的失败。往上抛，让 session 决定中止还是降级。
            raise
        except Exception as exc:  # noqa: BLE001
            return idx, None, str(exc)

    with ThreadPoolExecutor(max_workers=max(1, concurrency)) as pool:
        futures = [pool.submit(_run, pair) for pair in enumerate(targets)]
        try:
            for fut in as_completed(futures):
                idx, data, err = fut.result()
                done += 1
                if on_event:
                    title = (targets[idx].get("title") or "?")[:20]
                    if err:
                        on_event(f"[{done}/{len(targets)}] 失败 {title}: {err}")
                    else:
                        on_event(f"[{done}/{len(targets)}] {data['score']:>3} 分 "
                                 f"{data['verdict']:<5} [{data.get('resume', '')[:6]}] {title}")
                results[idx] = {**(data or _blank_result(f"模型调用失败: {err}"))}
        except (AuthError, RateLimitError):
            # 剩下的没跑的别再发请求，省得白等一轮
            for f in futures:
                f.cancel()
            raise

    return results
