"""CDP 五页冒烟：导航、平台切换、文件切换、使用引导、邮件事件、空态。

这是**回归网**，不是 WebView2 的真窗口验收。无头 Chrome 测不出缓存差异，
原生确认框也点不了；最终视觉判定仍由桌面窗口完成。

用法（先按 AGENTS.md 隔离数据）::

    BOSS_DATA_DIR=/d/tmp/bh-delta/data \
    BOSS_APPDATA_DIR=/d/tmp/bh-delta/appdata \
    .venv/Scripts/python.exe scripts/ui_smoke.py --port 9343 \
        --base http://127.0.0.1:8874 --shots work/ui-smoke

脚本只读 ``$BOSS_DATA_DIR/output`` 判断「切文件有没有造出以文件名命名的
目录」；它不会写配置，也不会碰真实 ``%APPDATA%``。
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import sys
import time
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

try:  # 作为模块导入（tests）时走相对导入；直接跑脚本时走同目录导入
    from .desktop_shot import Session
except ImportError:  # pragma: no cover - 直接执行脚本的路径
    try:
        from desktop_shot import Session
    except ModuleNotFoundError:
        # importlib 按文件路径加载本模块时，脚本目录不在 sys.path 上。
        import importlib.util

        _spec = importlib.util.spec_from_file_location(
            "desktop_shot", Path(__file__).with_name("desktop_shot.py")
        )
        _mod = importlib.util.module_from_spec(_spec)
        _spec.loader.exec_module(_mod)
        Session = _mod.Session


DEFAULT_PORT = 9343
DEFAULT_SHOTS = "work/ui-smoke"
DEFAULT_BASE = "http://127.0.0.1:8873"

CONTROL_BAR_STEP = 5  # 0-based；界面显示「步骤 6 / 7」
PLATFORMS = ("boss", "xhs", "zhaopin")


@dataclass
class Check:
    """一条检查：先执行动作（可选），再读 JS 表达式，最后跑断言。"""

    name: str
    expression: str
    assertion: Callable[[Any], bool]
    action: Callable[["Session", "SmokeContext"], None] | None = None
    shot: str | None = None
    kind: str = "browser"


@dataclass
class SmokeContext:
    base: str
    data_dir: Path
    labels: dict[str, str] = field(default_factory=dict)
    boss_files: list[str] = field(default_factory=list)
    xhs_files: list[str] = field(default_factory=list)
    boss_count: int = 0
    xhs_count: int = 0
    job_id: str = ""
    before_dirs: set[str] = field(default_factory=set)
    after_dirs: set[str] = field(default_factory=set)
    email_response: dict = field(default_factory=dict)


def js_str(value: str) -> str:
    return json.dumps(value, ensure_ascii=True)


def click_nav_js(label: str) -> str:
    """按导航按钮 title 点页签。

    不用 CSS ``[title="中文"]``：CDP 传中文属性选择器偶发匹配不上，
    逐项比 ``getAttribute`` 稳定得多。
    """
    return (
        "(()=>{const b=Array.from(document.querySelectorAll('nav button'))"
        f".find(x=>x.getAttribute('title')==={js_str(label)});"
        "if(!b)return false;b.click();return true})()"
    )


def click_button_text_js(text: str) -> str:
    return (
        "(()=>{const b=Array.from(document.querySelectorAll('button'))"
        f".find(x=>x.offsetParent&&x.textContent.trim()==={js_str(text)});"
        "if(!b)return false;b.click();return true})()"
    )


def click_button_title_js(title: str) -> str:
    return (
        "(()=>{const b=Array.from(document.querySelectorAll('button'))"
        f".find(x=>x.offsetParent&&x.getAttribute('title')==={js_str(title)});"
        "if(!b)return false;b.click();return true})()"
    )


def visible_js(selector: str) -> str:
    return (
        "(()=>{const el=document.querySelector(" + js_str(selector) + ");"
        "return !!el&&el.offsetParent!==null})()"
    )


ENGINE = (
    "document.querySelector('#app').__vue_app__.config.globalProperties"
    ".$pinia._s.get('engine')"
)


def wait_for(
    session: "Session",
    expression: str,
    timeout: float = 4.0,
    predicate: Callable[[Any], bool] | None = None,
    interval: float = 0.15,
) -> Any:
    """轮询等异步状态；超时返回最后一次读到的值，由断言决定 PASS/FAIL。"""
    deadline = time.monotonic() + timeout
    last = None
    while True:
        try:
            last = session.js(expression)
        except Exception:
            last = None
        ok = predicate(last) if predicate else bool(last)
        if ok or time.monotonic() >= deadline:
            return last
        time.sleep(interval)


def _read_json(path: str) -> list:
    with open(path, "r", encoding="utf-8") as f:
        data = json.load(f)
    return data if isinstance(data, list) else []


def load_fixtures(data_dir: Path) -> tuple[list[str], list[str], int, int, str]:
    """读取隔离目录里的假数据。至少两个文件，用来测切文件。"""
    boss = sorted(glob.glob(str(data_dir / "output" / "boss" / "jobs_*.json")),
                  reverse=True)
    xhs = sorted(glob.glob(str(data_dir / "output" / "xhs" / "jobs_*.json")),
                 reverse=True)
    if len(boss) < 2 or len(xhs) < 2:
        raise SystemExit(
            "隔离数据不足：$BOSS_DATA_DIR/output/{boss,xhs} 各需至少两个 jobs_*.json。"
            "先按 AGENTS.md 造张三 / zhangsan@example.com 的假数据。"
        )
    # 断言「页面显示的是最新一份」，不是两份文件的较小值。
    boss_jobs = len(_read_json(boss[0]))
    xhs_jobs = len(_read_json(xhs[0]))
    first = _read_json(xhs[0])
    job_id = str(first[0].get("encrypt_job_id") or "") if first else ""
    return ([os.path.basename(p) for p in boss],
            [os.path.basename(p) for p in xhs], boss_jobs, xhs_jobs, job_id)


def _labels(base: str) -> dict[str, str]:
    try:
        with urllib.request.urlopen(base.rstrip("/") + "/api/platforms", timeout=5) as r:
            data = json.loads(r.read().decode("utf-8"))
        return {p["name"]: p.get("display_name") or p["name"]
                for p in data.get("platforms", [])}
    except Exception:
        return {"boss": "BOSS 直聘", "xhs": "小红书", "zhaopin": "智联招聘"}


def _output_dirs(data_dir: Path) -> set[str]:
    out = data_dir / "output"
    return {p.name for p in out.iterdir() if p.is_dir()} if out.is_dir() else set()


def _post_json(url: str, body: dict, timeout: float = 10.0) -> dict:
    req = urllib.request.Request(
        url,
        data=json.dumps(body).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


def _platform_filter_state(ctx: SmokeContext) -> str:
    return (
        "(()=>{const e=" + ENGINE + ";"
        "return {site:e.params.site,count:e.jobs.length,file:e.currentFile,"
        "files:e.resultFiles,"
        "header:(document.querySelector('header')||{}).innerText||'',"
        "bossTab:!!document.querySelector('[data-platform-tab=boss]')"
        "&&document.querySelector('[data-platform-tab=boss]')"
        ".parentElement.className.includes('bg-bg-raised'),"
        "xhsTab:!!document.querySelector('[data-platform-tab=xhs]')"
        "&&document.querySelector('[data-platform-tab=xhs]')"
        ".parentElement.className.includes('bg-bg-raised')}})()"
    )


def build_checks(ctx: SmokeContext) -> list[Check]:
    """检查表。顺序就是执行顺序；每一行都是 (name, JS 表达式, 断言)。"""
    boss_label = ctx.labels.get("boss", "BOSS 直聘")
    xhs_label = ctx.labels.get("xhs", "小红书")
    boss_latest = ctx.boss_files[0]
    xhs_latest = ctx.xhs_files[0]
    xhs_second = ctx.xhs_files[1]
    second_date = xhs_second.replace("jobs_", "").replace(".json", "")

    def nav_action(label: str):
        def run(session: "Session", _ctx: SmokeContext) -> None:
            session.js(click_nav_js(label))
        return run

    checks: list[Check] = []

    for name, label, selector, shot in (
        ("page-operation", "操作", "#op-split-container", "01-operation.png"),
        ("page-jobs", "岗位", "#result-table-panel", "02-jobs.png"),
        ("page-review", "复核", "#review-page", "03-review.png"),
        ("page-stats", "分析统计", ".stats-page", "04-stats.png"),
    ):
        checks.append(Check(
            name=name,
            expression=visible_js(selector),
            assertion=bool,
            action=nav_action(label),
            shot=shot,
        ))

    settings_visible = (
        "(()=>{const h=Array.from(document.querySelectorAll('h2'))"
        ".find(x=>x.textContent.trim()==='设置'&&x.offsetParent);"
        "return !!h&&document.body.innerText.includes('四组配置各自保存')})()"
    )
    checks.append(Check(
        name="page-settings",
        expression=settings_visible,
        assertion=bool,
        action=nav_action("设置"),
        shot="05-settings.png",
    ))

    def switch_platform_action(session: "Session", _ctx: SmokeContext) -> None:
        session.js(click_nav_js("岗位"))
        wait_for(session, visible_js(".card.flex.flex-col.overflow-x-hidden")
                 + "||" + visible_js("#result-table-panel"), timeout=3)
        session.js(click_button_text_js("刷新"))
        wait_for(session, ENGINE + f".jobs.length>={ctx.boss_count}", timeout=5)
        session.js(
            "window.__uiSmoke={"
            "bossCount:" + ENGINE + ".jobs.length,"
            "bossFile:" + ENGINE + ".currentFile,"
            "header:(document.querySelector('header')||{}).innerText||'',"
            "bossActive:!!document.querySelector('[data-platform-tab=boss]')"
            "&&document.querySelector('[data-platform-tab=boss]')"
            ".parentElement.className.includes('bg-bg-raised')};"
            "const t=document.querySelector('[data-platform-tab=xhs]');"
            "if(t)t.click();"
        )
        wait_for(session, ENGINE + ".params.site==='xhs'", timeout=4)
        wait_for(
            session,
            ENGINE + f".jobs.length==={ctx.xhs_count}&&"
            + ENGINE + f".currentFile==={js_str(xhs_latest)}",
            timeout=4,
        )

    switch_state = (
        "(()=>{const e=" + ENGINE + ";const b=window.__uiSmoke||{};"
        "return {site:e.params.site,count:e.jobs.length,file:e.currentFile,"
        "header:(document.querySelector('header')||{}).innerText||'',"
        "baseline:b,xhsTab:!!document.querySelector('[data-platform-tab=xhs]')"
        "&&document.querySelector('[data-platform-tab=xhs]')"
        ".parentElement.className.includes('bg-bg-raised')}})()"
    )
    checks.append(Check(
        name="platform-autoload-xhs",
        expression=switch_state,
        assertion=lambda v: (
            v.get("site") == "xhs"
            and v.get("count") == ctx.xhs_count
            and v.get("file") == xhs_latest
            and xhs_label in (v.get("header") or "")
            and v.get("xhsTab") is True
            and boss_label in ((v.get("baseline") or {}).get("header") or "")
            and (v.get("baseline") or {}).get("bossActive") is True
        ),
        action=switch_platform_action,
    ))

    def switch_file_action(session: "Session", _ctx: SmokeContext) -> None:
        if session.js(ENGINE + ".params.site") != "xhs":
            session.js("document.querySelector('[data-platform-tab=xhs]')?.click()")
            wait_for(session, ENGINE + ".params.site==='xhs'", timeout=4)
        session.js(click_button_text_js("刷新"))
        wait_for(
            session,
            ENGINE + f".jobs.length==={ctx.xhs_count}&&"
            + ENGINE + f".currentFile==={js_str(xhs_latest)}",
            timeout=5,
        )
        session.js(
            "window.__uiSmokeFetchUrls=[];"
            "if(!window.__uiSmokeOrigFetch){"
            "window.__uiSmokeOrigFetch=window.fetch;"
            "window.fetch=function(...args){"
            "try{window.__uiSmokeFetchUrls.push(String(args[0]||''))}catch(e){}"
            "return window.__uiSmokeOrigFetch.apply(this,args)};}"
        )
        _ctx.before_dirs = _output_dirs(_ctx.data_dir)
        session.js(
            "(()=>{const t=Array.from(document.querySelectorAll('.gselect__trigger'))"
            ".find(x=>x.offsetParent&&x.textContent.trim().endsWith('.json'));"
            "if(!t)return false;t.click();return true})()"
        )
        wait_for(
            session,
            "Array.from(document.querySelectorAll('.gselect__option'))"
            f".some(x=>x.offsetParent&&x.textContent.trim()==={js_str(xhs_second)})",
            timeout=3,
        )
        session.js(
            "(()=>{const o=Array.from(document.querySelectorAll('.gselect__option'))"
            f".find(x=>x.offsetParent&&x.textContent.trim()==={js_str(xhs_second)});"
            "if(!o)return false;o.click();return true})()"
        )
        wait_for(session, "window.__uiSmokeFetchUrls.length>0", timeout=4)
        time.sleep(0.4)
        _ctx.after_dirs = _output_dirs(_ctx.data_dir)
        session.js(
            "window.__uiSmokeNewDirs="
            + json.dumps(sorted(_ctx.after_dirs - _ctx.before_dirs))
        )

    file_state = (
        "(()=>{const e=" + ENGINE + ";"
        "return {site:e.params.site,count:e.jobs.length,file:e.currentFile,"
        "urls:(window.__uiSmokeFetchUrls||[]).filter(u=>u.includes('/api/results')),"
        "newDirs:window.__uiSmokeNewDirs||[]}})()"
    )
    checks.append(Check(
        name="file-switch-keeps-platform",
        expression=file_state,
        assertion=lambda v: (
            v.get("site") == "xhs"
            and v.get("file") == xhs_second
            and any(("platform=xhs" in u) for u in (v.get("urls") or []))
            and any(("date=" + second_date) in u for u in (v.get("urls") or []))
            and not v.get("newDirs")
            and not (ctx.after_dirs - ctx.before_dirs)
        ),
        action=switch_file_action,
    ))

    def tour_action(session: "Session", _ctx: SmokeContext) -> None:
        session.js(click_nav_js("分析统计"))
        wait_for(session, visible_js(".stats-page"), timeout=3)
        session.js(click_button_title_js("使用引导"))
        wait_for(session, visible_js(".tour-card"), timeout=3)
        for _ in range(CONTROL_BAR_STEP + 2):
            text = session.js("(document.querySelector('.tour-card')||{}).innerText||''")
            import re
            m = re.search(r"步骤\s*(\d+)\s*/\s*(\d+)", text or "")
            if m and int(m.group(1)) > CONTROL_BAR_STEP:
                break
            session.js(click_button_text_js("下一步"))
            wait_for(
                session,
                "(document.querySelector('.tour-card')||{}).innerText||''",
                timeout=2,
                predicate=lambda t: bool(re.search(r"步骤\s*[2-9]", t or "")),
            )
        wait_for(session, visible_js("#control-bar-main"), timeout=1.5)

    tour_state = (
        "(()=>{const el=document.querySelector('#control-bar-main');"
        "return {visible:!!el&&el.offsetParent!==null,"
        "page:(Array.from(document.querySelectorAll('nav button'))"
        ".find(x=>x.classList.contains('is-on'))||{}).getAttribute"
        "?Array.from(document.querySelectorAll('nav button'))"
        ".find(x=>x.classList.contains('is-on')).getAttribute('title'):'',"
        "tour:(document.querySelector('.tour-card')||{}).innerText||''}})()"
    )
    checks.append(Check(
        name="onboarding-control-bar-visible",
        expression=tour_state,
        assertion=lambda v: v.get("visible") is True,
        action=tour_action,
    ))

    def email_action(session: "Session", _ctx: SmokeContext) -> None:
        before = session.js(ENGINE + ".taskOrder.length")
        session.js("window.__uiSmokeTaskBefore=" + json.dumps(before))
        _ctx.email_response = _post_json(
            _ctx.base.rstrip("/") + "/api/email/send",
            {
                "file": xhs_latest,
                "platform": "xhs",
                "job_ids": [ctx.job_id],
                "dry_run": True,
            },
        )
        wait_for(
            session,
            ENGINE + f".taskOrder.length!=={int(before or 0)}",
            timeout=2.5,
        )

    email_state = (
        "(()=>{const e=" + ENGINE + ";"
        "return {before:window.__uiSmokeTaskBefore,"
        "after:e.taskOrder.length,tasks:e.taskOrder}})()"
    )
    checks.append(Check(
        name="email-send-no-task",
        expression=email_state,
        assertion=lambda v: (
            ctx.email_response.get("ok") is True
            and v.get("before") == v.get("after")
        ),
        action=email_action,
    ))

    def empty_action(session: "Session", _ctx: SmokeContext) -> None:
        session.js(click_nav_js("岗位"))
        wait_for(
            session,
            visible_js("#result-table-panel") + "||"
            + visible_js(".card.flex.flex-col.overflow-x-hidden"),
            timeout=3,
        )
        session.js("document.querySelector('[data-platform-tab=zhaopin]')?.click()")
        wait_for(session, ENGINE + ".params.site==='zhaopin'", timeout=4)
        wait_for(
            session,
            "(()=>{const r=document.querySelector('#result-table-panel')||"
            "Array.from(document.querySelectorAll('.card'))"
            ".find(x=>x.offsetParent&&x.innerText.includes('岗位列表'));"
            "return !!r&&r.innerText.includes('暂无数据')})()",
            timeout=4,
        )

    empty_state = (
        "(()=>{const r=document.querySelector('#result-table-panel')||"
        "Array.from(document.querySelectorAll('.card'))"
        ".find(x=>x.offsetParent&&x.innerText.includes('岗位列表'));"
        "const t=r?r.innerText:'';"
        "return {found:!!r,text:t.slice(0,200),"
        "hasEmpty:t.includes('暂无数据')||t.includes('没有符合'),"
        "hasError:/加载失败|出错|Cannot read|TypeError/.test(t)}})()"
    )
    checks.append(Check(
        name="empty-platform-state",
        expression=empty_state,
        assertion=lambda v: (
            v.get("found") is True
            and v.get("hasEmpty") is True
            and v.get("hasError") is not True
        ),
        action=empty_action,
    ))

    return checks


def bootstrap(session: "Session") -> None:
    """压掉首次向导/风险页，并准备好三个平台标签；只动这个测试 profile。"""
    session.js(
        "localStorage.setItem('boss-helper:onboarding-completed','true');"
        "localStorage.setItem('boss-helper:risk-acknowledged','true');"
        "localStorage.setItem('boss-helper:open-platforms',"
        + js_str(json.dumps(list(PLATFORMS))) + ");"
        "localStorage.setItem('boss-helper:last-platform','boss');true"
    )
    session.call("Page.reload", {"ignoreCache": True})
    wait_for(
        session,
        "!!(document.querySelector('#app')&&document.querySelector('#app').__vue_app__"
        "&&document.querySelector('#op-split-container'))",
        timeout=10,
    )


def summarize(results: list[tuple[str, bool]]) -> tuple[int, int, int]:
    passed = sum(1 for _, ok in results if ok)
    failed = len(results) - passed
    return passed, failed, 0 if failed == 0 else 1


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="CDP 五页冒烟")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT)
    parser.add_argument("--shots", default=DEFAULT_SHOTS)
    parser.add_argument("--base", default=DEFAULT_BASE)
    return parser.parse_args(argv)


def _compact(value: Any, limit: int = 420) -> str:
    try:
        text = json.dumps(value, ensure_ascii=False, default=str)
    except Exception:
        text = repr(value)
    return text if len(text) <= limit else text[:limit] + "…"


def run(checks: list[Check], session: "Session", ctx: SmokeContext,
        shots_dir: Path) -> int:
    shots_dir.mkdir(parents=True, exist_ok=True)
    results: list[tuple[str, bool]] = []
    for check in checks:
        value: Any = None
        ok = False
        try:
            if check.action:
                check.action(session, ctx)
            value = session.js(check.expression)
            ok = bool(check.assertion(value))
        except Exception as exc:  # 单条失败不能中断其余检查
            value = {"error": f"{type(exc).__name__}: {exc}"}
        if check.shot:
            try:
                session.screenshot(str(shots_dir / check.shot))
            except Exception as exc:
                value = {"value": value, "shot_error": str(exc)}
        results.append((check.name, ok))
        print(f"[{'PASS' if ok else 'FAIL'}] {check.name} = {_compact(value)}")
    passed, failed, code = summarize(results)
    print(f"\n{passed} passed / {failed} failed")
    return code


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    data_dir = (os.environ.get("BOSS_DATA_DIR") or "").strip()
    if not data_dir:
        raise SystemExit("拒绝运行：先设 BOSS_DATA_DIR 指向隔离数据目录（AGENTS.md）")
    ctx = SmokeContext(base=args.base, data_dir=Path(data_dir))
    (ctx.boss_files, ctx.xhs_files, ctx.boss_count,
     ctx.xhs_count, ctx.job_id) = load_fixtures(ctx.data_dir)
    ctx.labels = _labels(args.base)

    session = Session(args.port)
    try:
        session.call("Emulation.setDeviceMetricsOverride", {
            "width": 1440, "height": 900, "deviceScaleFactor": 1,
            "mobile": False,
        })
        bootstrap(session)
        return run(build_checks(ctx), session, ctx, Path(args.shots))
    finally:
        session.close()


if __name__ == "__main__":
    sys.exit(main())
