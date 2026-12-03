"""按简历给岗位打分、判定是否投递，并生成招呼语。

一轮筛选 = 每个岗位一次模型调用。串行太慢，所以用线程池并发，
但并发度受 ai.concurrency 限制（本地代理扛不住太高并发）。

提示词默认值在 ``src/ai/prompts.py``，这里只取生效版本（用户可在
``prompts/`` 下覆盖）。常量不在这里留副本——两份默认值迟早会走岔。
"""
import json
from concurrent.futures import ThreadPoolExecutor, as_completed

from src.ai.client import AuthError, RateLimitError
from src.ai.prompts import load_prompts
from src.ai.resume import resume_digest


def _brief(job: dict, jd_limit: int = 1200) -> dict:
    return {
        "title": job.get("title") or "",
        "company": job.get("company") or "",
        "stage": job.get("company_stage") or "",
        "scale": job.get("company_scale") or "",
        "industry": f" · {job['industry']}" if job.get("industry") else "",
        "salary": job.get("salary") or "",
        "experience": job.get("experience") or "不限",
        "degree": job.get("degree") or "不限",
        "location": job.get("location") or "",
        "skills": "、".join(job.get("skills") or []) or "未标注",
        "welfare": "、".join((job.get("welfare") or [])[:8]) or "未标注",
        "intro": (job.get("company_intro") or "")[:300],
        "jd": (job.get("jd") or "")[:jd_limit],
    }


def _blank_result(reason: str) -> dict:
    return {"score": 0, "verdict": "skip", "reasons": [reason], "gaps": [], "greeting": ""}


def analyze_job(client, job: dict, resume_text: str) -> dict:
    """单条岗位：一次模型调用，返回 score/verdict/reasons/gaps/greeting。"""
    if not (job.get("jd") or "").strip():
        return _blank_result("详情页没有 JD 正文（可能脱敏或未加载），无法判断，建议重新采集")

    brief = _brief(job)
    system, user_tmpl = load_prompts()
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
                concurrency: int = 4, on_event=None) -> list:
    """并发筛选。

    resume_for(job) -> (label, 简历正文)：每个岗位可以用不同的简历，
    由调用方决定路由规则（见 ResumeLibrary.pick）。
    返回与 jobs 同序的结果列表，每项带 resume 字段。
    """
    targets = jobs[:limit] if limit else list(jobs)
    results = [None] * len(targets)
    done = 0

    def _run(idx_job):
        idx, job = idx_job
        try:
            label, text = resume_for(job)
            data = analyze_job(client, job, text)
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
