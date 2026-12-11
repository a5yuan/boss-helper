"""FastAPI 后端：REST 控制接口 + WebSocket 实时事件流 + 静态前端托管。"""
import asyncio
import glob
import importlib
import json
import locale
import os
import pathlib
import pkgutil
import queue
import subprocess
import sys
import tempfile
import threading
import time
import uuid
from datetime import datetime, timedelta

import requests
from fastapi import FastAPI, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

import src.adapters
from src import app_paths
from src._version import __version__
from src.adapters.registry import create_adapter
from src.ai.screen import channel_for_platform
from src.config import (
    DEFAULT_PLATFORM,
    get_config,
    load_ai_config,
    load_email_config,
    load_start_params,
    save_config,
    save_start_params,
)
from src.core.cities import get_cities, refresh_from_browser
from src.email.compose import build_draft
from src.email.guard import check_send
from src.email.routing import draft_for_job
from src.email.sender import load_history, record_sent, send_mail
from src.update import UpdateError, apply_update, check_latest, download

from .session import session
from .tracer import tracer

app = FastAPI(title="云隼 GUI")

# 开发期前端跑在 Vite (5173)，放开跨域便于联调
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


class StartParams(BaseModel):
    count: int = 20
    browser_type: str = "chrome"
    site: str = "boss"
    # 可选的平台别名；传了就覆盖 site（run_collection 只认 site）
    platform: str | None = None
    new_chrome: bool = False
    tag: str | None = None
    # 以下字段保留但不再由前端发起（默认关闭关键词路线）
    keyword_search: bool = False
    query: str = ""
    city_code: str | None = None
    city_name: str | None = None
    salary_min: int | None = None
    salary_max: int | None = None
    tag_sync: bool = False
    safe_mode: bool = True
    fast: bool = False
    speed: str = "slow"
    job_type: str = ""
    degrees: list[str] = []
    experience: list[str] = []
    salary_fuzzy: bool = False


class AckBody(BaseModel):
    payload: str = ""


class ConfigBody(BaseModel):
    browser_type: str = "chrome"
    browser_path: str | None = None
    output_dir: str | None = None


def _dump(model: BaseModel) -> dict:
    return model.model_dump() if hasattr(model, "model_dump") else model.dict()


_platform_cache: list[dict] | None = None


def platform_catalog() -> list[dict]:
    """已注册平台目录（名字 + 显示名）。

    导入 ``src/adapters`` 下的每个模块触发自注册，再用公开的 ``create_adapter``
    取显示名；``base`` / ``registry`` 这类不注册适配器的模块会被跳过。
    默认平台排第一，其余按名字排序。新增平台只需要建目录，这里不用改。
    """
    global _platform_cache
    if _platform_cache is not None:
        return _platform_cache

    names: list[str] = []
    for info in pkgutil.iter_modules(src.adapters.__path__):
        try:
            importlib.import_module(f"{src.adapters.__name__}.{info.name}")
            adapter = create_adapter(info.name)
        except Exception:
            continue
        # hidden 适配器只给测试用，不进用户可见的平台选择
        if getattr(adapter, "hidden", False):
            continue
        names.append(info.name)

    names.sort()
    if DEFAULT_PLATFORM in names:
        names.remove(DEFAULT_PLATFORM)
        names.insert(0, DEFAULT_PLATFORM)
    # 默认值按语义取：supports_* 缺省为「支持」，requires_keyword_search 缺省为「不强制」。
    # 两个方向不能共用一个默认值，否则 BOSS 会被误标成强制关键词。
    defaults = {
        "supports_city": True, "supports_salary": True, "supports_job_nature": True,
        "supports_degree": True, "supports_experience": True,
        "requires_keyword_search": False,
    }
    _platform_cache = []
    for name in names:
        adapter = create_adapter(name)
        entry = {"name": name,
                 "display_name": getattr(adapter, "display_name", "") or name}
        # 能力声明随平台一起下发，前端据此决定显示哪些筛选框
        for cap, fallback in defaults.items():
            entry[cap] = bool(getattr(adapter, cap, fallback))
        # 推荐检索词（ADR-0012）：检索词直接决定来的是招聘方还是求职者，
        # 把实测有效的词下发，前端渲染成可点的标签。没有就不下发空数组。
        entry["suggested_queries"] = list(getattr(adapter, "suggested_queries", ()) or ())
        # 投递渠道随平台下发（ADR-0009）：email 的平台（小红书）在复核页发邮件，
        # 其余平台走站内沟通。前端据此决定显示「一键发送邮件」还是「批量填」。
        entry["delivery_channel"] = channel_for_platform(name)
        _platform_cache.append(entry)
    return _platform_cache


@app.get("/api/platforms")
def api_platforms():
    """给前端平台选择器用的平台列表。"""
    return {"ok": True, "platforms": platform_catalog()}


_adapter_names_cache: list[str] | None = None


def _known_adapter_names() -> list[str]:
    """能实例化的适配器名，**含 hidden**（fake 是测试用的真实平台）。

    ``platform_catalog()`` 只下发用户可见的平台；但接口校验要认得 hidden
    平台，否则内部调用和测试传 ``fake`` 会被误判成未知平台。
    """
    global _adapter_names_cache
    if _adapter_names_cache is not None:
        return _adapter_names_cache
    names: list[str] = []
    for info in pkgutil.iter_modules(src.adapters.__path__):
        try:
            importlib.import_module(f"{src.adapters.__name__}.{info.name}")
            create_adapter(info.name)
        except Exception:
            continue
        names.append(info.name)
    names.sort()
    _adapter_names_cache = names
    return names


def _require_platform(platform: str) -> str:
    """校验 platform 是已注册平台，未知值直接 400。

    必须在 ``get_config`` 之前调用：``load_config`` 会把
    ``output/{platform}`` 建出来，先落目录再报错就晚了。
    白名单取自适配器注册表（与 /api/platforms 同源），
    不用 ``known_platforms()``——那个按已有输出子目录反推，恰好会把垃圾目录
    也认成合法平台。
    """
    name = platform.strip()
    if name not in _known_adapter_names():
        visible = [p["name"] for p in platform_catalog()]
        raise HTTPException(
            status_code=400,
            detail=f"未知平台: {name or '(空)'}；可选: {', '.join(visible)}",
        )
    return name


@app.get("/api/config")
def api_config(browser_type: str = "chrome"):
    from src.config import config_error

    cfg = get_config(browser_type)
    return {
        "browser_path": cfg.get("browser_path", ""),
        "profile_dir": cfg.get("profile_dir", ""),
        "output_dir": cfg.get("output_dir", ""),
        "humanize": cfg.get("humanize", {}),
        "running": session.running,
        # config.yaml 解析失败时这里非空，界面据此提示（否则用户看到的是"全部默认"）
        "config_error": config_error(),
    }


@app.post("/api/config")
def api_save_config(body: ConfigBody):
    """写回 config.yaml（浏览器路径 / 输出目录），返回最新配置。"""
    save_config(
        body.browser_type,
        browser_path=body.browser_path,
        output_dir=body.output_dir,
    )
    cfg = get_config(body.browser_type)
    return {
        "ok": True,
        "browser_path": cfg.get("browser_path", ""),
        "output_dir": cfg.get("output_dir", ""),
    }


@app.get("/api/start-params")
def api_get_start_params(platform: str | None = None):
    """返回某平台已保存的运行参数。``platform`` 走 query string，不传用默认平台。"""
    return load_start_params(platform)


@app.post("/api/start-params")
def api_save_start_params(body: dict, platform: str | None = None):
    """保存某平台的运行参数。平台取自 query ``platform``，缺省时回退到 body 里的
    ``platform`` / ``site``，再缺省用默认平台。只写该平台段，别的平台不动。"""
    name = str(platform or body.get("platform") or body.get("site") or "").strip() or None
    ok = save_start_params(body, name)
    return {"ok": ok}


@app.post("/api/start-params/reset")
def api_reset_start_params(platform: str | None = None):
    """把某平台的运行参数重置为默认值。只清该平台段。"""
    ok = save_start_params({}, platform)
    return {"ok": ok}


@app.get("/api/cities")
def api_get_cities():
    """返回城市列表（内置常用城市，缓存优先）。"""
    return {"cities": get_cities()}


@app.post("/api/cities/refresh")
def api_refresh_cities(browser_type: str = "chrome"):
    """基于已登录的浏览器获取完整城市列表，缓存后返回。"""
    cities, error = refresh_from_browser(browser_type)
    if error:
        return {"ok": False, "error": error, "cities": get_cities()}
    return {"ok": True, "cities": cities}


@app.post("/api/start")
def api_start(params: StartParams):
# 手动模式：用户已在浏览器里做完搜索/筛选，不在这里重复校验
    body = _dump(params)
    platform = body.pop("platform", None)
    if platform:
        body["site"] = platform
    # start_scope 有副作用（开启追踪作用域），返回值这里用不到，不要改成删掉调用
    tracer.start_scope("collect-start")
    tracer.entry("app.py:api_start", "分析任务启动", params.model_dump(), scope="collect-start")
    try:
        task_id = session.start(body)
    except RuntimeError as exc:
        return {"ok": False, "error": str(exc)}
    return {"ok": True, "task_id": task_id}


@app.post("/api/stop")
def api_stop(task_id: str | None = None):
    session.stop(task_id)
    return {"ok": True}


@app.post("/api/pause")
def api_pause(task_id: str | None = None):
    session.pause(task_id)
    return {"ok": True}


@app.post("/api/resume")
def api_resume(task_id: str | None = None):
    session.resume(task_id)
    return {"ok": True}


@app.post("/api/ack")
def api_ack(body: AckBody, task_id: str | None = None):
    session.ack(body.payload, task_id)
    return {"ok": True}


@app.get("/api/status")
def api_status(task_id: str | None = None):
    ctrl = session.controller(task_id)
    return {
        "task_id": task_id or session.current_task_id,
        "running": session.running,
        "state": ctrl.state if ctrl else "idle",
        "progress": ctrl.latest_progress if ctrl else {"done": 0, "total": 0, "stats": {}},
        "pending_action": ctrl.pending_action if ctrl else None,
        # 失败段（collect / screen / fill / None），供前端判断「重试」只重跑哪一段
        "failed_stage": getattr(ctrl, "failed_stage", None) if ctrl else None,
    }


@app.get("/api/results")
def api_results(date: str | None = None, output_dir: str | None = None,
                platform: str | None = None):
    """最新（或指定日期）岗位 JSON。

    传 ``platform`` 时按平台解析输出目录；不传时沿用旧行为（``output_dir`` 或默认平台）。
    """
    if platform:
        # 先校验再 load_config：后者会 os.makedirs(output/{platform})，
        # 未知值（前端把文件名主干当平台传过来）会在 output 下留垃圾目录。
        out = get_config("chrome", platform=_require_platform(platform)).get("output_dir", "")
    elif output_dir:
        out = output_dir
    else:
        out = get_config("chrome").get("output_dir", "")
    files = sorted(glob.glob(os.path.join(out, "jobs_*.json")), reverse=True)
    if not files:
        return {"jobs": [], "file": None, "files": []}
    target = files[0]
    if date:
        for f in files:
            if date in os.path.basename(f):
                target = f
                break
    try:
        with open(target, "r", encoding="utf-8") as f:
            jobs = json.load(f)
    except Exception:
        jobs = []
    return {
        "jobs": jobs,
        "file": os.path.basename(target),
        "files": [os.path.basename(x) for x in files],
    }


@app.websocket("/ws")
async def ws_endpoint(ws: WebSocket):
    await ws.accept()
    # 连接时先推活任务快照；没有活任务时退回最后一次终态，前端刷新后能恢复状态
    for ev in session.snapshot_events():
        await ws.send_json(ev)
    try:
        while True:
            # 一条连接转发所有平台的采集事件，每条事件自带 task_id
            for ev in session.drain_events():
                await ws.send_json(ev)
            # 邮件批量发送的进度事件走同一条连接（形状里带 type 区分）
            for ev in _drain_email_events():
                await ws.send_json(ev)
            await asyncio.sleep(0.15)
    except WebSocketDisconnect:
        # 正常断开（关窗口/刷新），不记
        pass
    except Exception as exc:  # noqa: BLE001
        # 之前这里静默退出，前端只看到"未连接"，不知道是断网还是服务端抛了异常
        tracer.entry("app.py:ws_events", "事件转发中断",
                     {"exc_type": type(exc).__name__, "exc": str(exc)}, scope="error")


@app.post("/__debug_log")
async def api_debug_log(request: Request):
    """Vite 中间件端点：接收前端日志并写入标准 TraceLink"""
    try:
        body = await request.json()
        layer = body.get("layer", "FE-UI")
        fn = body.get("fn", "unknown")
        msg = body.get("msg", "")
        data = body.get("data", {})
        scope = body.get("scope")
        
        # 真正还原前端日志的层级并转发到标准 Tracer
        from tracelink import tracer as standard_tracer
        standard_tracer.custom(layer, fn, msg, data, scope=scope)
    except Exception:
        pass
    return {"ok": True}


@app.get("/api/debug/status")
def api_debug_status():
    """返回调试追踪器状态"""
    return {
        "enabled": tracer.is_enabled(),
        "scopes": tracer.get_enabled_scopes(),
        "active": list(tracer.get_enabled_scopes()),
    }


@app.delete("/__debug_log")
def api_debug_clear():
    """清空日志文件"""
    tracer.clear()
    tracer.reset_files()
    return {"ok": True}


@app.get("/__debug_log")
def api_debug_read():
    """读取日志文件内容（供调试面板使用）"""
    from pathlib import Path
    project_root = Path(__file__).resolve().parents[1]
    log_path = project_root / ".tracelink" / "trace.ndjson"
    try:
        if log_path.exists():
            with open(log_path, "r", encoding="utf-8") as f:
                return f.read()
    except Exception:
        pass
    return ""


class ScopesBody(BaseModel):
    scopes: list


class EnableBody(BaseModel):
    enabled: bool


@app.post("/api/debug/scopes")
def api_debug_set_scopes(body: ScopesBody):
    """设置启用的 Scope 列表"""
    scopes = set(body.scopes)
    tracer.enable_all_scopes()  # reset first
    if "*" in scopes:
        pass  # all enabled
    else:
        tracer.disable_all_scopes()
        for s in scopes:
            tracer.enable_scope(s)
    return {"ok": True}


@app.post("/api/debug/enable")
def api_debug_set_enable(body: EnableBody):
    """设置全局开关"""
    tracer.set_enabled(body.enabled)
    return {"ok": True}


@app.get("/__debug_panel")
def api_debug_panel():
    """返回调试面板 HTML"""
    panel_path = pathlib.Path(__file__).resolve().parents[1] / "webui" / "public" / "__debug_panel.html"
    try:
        with open(panel_path, "r", encoding="utf-8") as f:
            return HTMLResponse(content=f.read())
    except Exception:
        return HTMLResponse(content="<h1>Panel not found</h1>", status_code=404)


# ── 复核队列：状态跟踪 + 浏览器定位 + 招呼语填充 ────────────────────────────

from src.runtime import get_runtime  # noqa: E402
from src.tracking import TrackingError, track_key  # noqa: E402


class TrackBody(BaseModel):
    security_id: str = ""
    encrypt_job_id: str = ""
    status: str
    note: str = ""
    platform: str = ""


class FocusBody(BaseModel):
    security_id: str = ""
    encrypt_job_id: str = ""
    open_chat: bool = True  # 定位后自动点「立即沟通」打开聊天窗
    platform: str = ""      # 复核页传入当前平台；缺省沿用岗位记录 / 默认平台


class GreetBody(BaseModel):
    security_id: str = ""
    encrypt_job_id: str = ""
    text: str | None = None
    platform: str = ""


def _job_files() -> list:
    """按时间倒序返回所有采集结果文件。"""
    out = get_config("chrome").get("output_dir", "")
    return sorted(glob.glob(os.path.join(out, "jobs_*.json")), reverse=True)


def _latest_jobs() -> list:
    files = _job_files()
    if not files:
        return []
    try:
        with open(files[0], "r", encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, list) else []
    except Exception:
        return []


def _find_job(security_id: str = "", encrypt_job_id: str = "") -> dict | None:
    """优先在最新文件里找；复核历史文件时也能回退到旧文件。"""
    for path in _job_files():
        try:
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
        except Exception:
            continue
        if not isinstance(data, list):
            continue
        for j in data:
            if encrypt_job_id and j.get("encrypt_job_id") == encrypt_job_id:
                return j
            if security_id and j.get("security_id") == security_id:
                return j
    return None


def _platform_label(platform: str | None) -> str:
    """平台显示名，只用于给用户看的错误文案。"""
    name = platform or DEFAULT_PLATFORM
    for p in platform_catalog():
        if p["name"] == name:
            return p.get("display_name") or name
    # 目录里没有不一定是不存在（hidden 平台不在目录里），直接从适配器取显示名
    try:
        return getattr(create_adapter(name), "display_name", "") or name
    except Exception:
        return name


def _with_browser(fn, prefer_chat: bool = False, platform: str | None = None):
    """连接到正在运行的调试浏览器，执行 fn(bm, page)。"""
    if session.running_for(platform):
        return {"ok": False, "error": "该平台采集任务正在运行，请先停止再定位"}
    try:
        adapter = create_adapter(platform)
    except ValueError as exc:
        return {"ok": False, "error": str(exc)}
    from src.core.browser import BrowserManager

    bm = BrowserManager(config=get_config("chrome", platform=platform))
    if not bm.try_connect_existing():
        return {"ok": False, "error": f"{_platform_label(platform)} 尚未启动，先跑一次采集"}
    # 只考虑本平台真正的标签页；shared_worker 的 URL 里也含 geek-chat，不能选它
    pages = [p for p in bm.list_pages()
             if p.get("type") == "page" and adapter.owns_url(p.get("url", ""))]
    page = None
    if prefer_chat:
        chat = [p for p in pages if "chat" in p.get("url", "")]
        page = chat[-1] if chat else None
    if page is None:
        best = adapter.pick_target(bm.list_pages())
        page = best if (best and best.get("type") == "page") else (pages[0] if pages else None)
    if not page:
        return {"ok": False, "error": f"没有找到 {_platform_label(platform)} 标签页"}
    try:
        bm.connect_ws(page["webSocketDebuggerUrl"])
        return fn(bm, page)
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": f"{type(exc).__name__}: {exc}"}
    finally:
        try:
            bm.disconnect()
        except Exception:
            pass


@app.get("/api/tracking")
def api_tracking(platform: str | None = None):
    return get_runtime(platform).tracker.all()


@app.post("/api/tracking")
def api_tracking_set(body: TrackBody):
    key = track_key(body.security_id, body.encrypt_job_id)
    if not key:
        return {"ok": False, "error": "缺少岗位 ID"}
    try:
        return {"ok": True, "record": get_runtime(body.platform or None).tracker.set(
            key, body.status, body.note)}
    except (ValueError, TrackingError) as exc:
        return {"ok": False, "error": str(exc)}


def _wait_ready(bm, timeout: float = 10.0) -> bool:
    """等待当前标签页导航完成（导航过程中 evaluate 可能短暂失败，忽略重试）。"""
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            if bm.get_value(bm.evaluate("document.readyState")) == "complete":
                return True
        except Exception:
            pass
        time.sleep(0.4)
    return False


def _click_chat(bm, attempts: int = 6, interval: float = 0.35) -> dict:
    """定位后点「立即沟通」打开聊天窗；面板渲染有延迟，最多重试约 2 秒。"""
    from src.core.js_loader import load_js

    js = load_js("click_chat.js")
    last = {"ok": False, "reason": "未执行"}
    for _ in range(attempts):
        try:
            res = bm.evaluate(js)
            raw = bm.get_value(res)
            if isinstance(raw, str):
                try:
                    last = json.loads(raw)
                except Exception:
                    last = {"ok": False, "reason": raw}
            elif isinstance(raw, dict):
                last = raw
            else:
                last = {"ok": False, "reason": "无效返回值"}
        except Exception as exc:  # noqa: BLE001
            # 点击可能已触发页面跳转并销毁执行上下文，此时无法再确认结果
            last = {"ok": False, "reason": f"执行异常: {exc}"}
            break
        if last.get("ok"):
            time.sleep(0.5)  # 给聊天窗口打开留出时间
            return last
        time.sleep(interval)
    return last


@app.post("/api/focus")
def api_focus(body: FocusBody):
    if not (body.security_id or body.encrypt_job_id):
        return {"ok": False, "error": "缺少岗位 ID"}
    job = _find_job(body.security_id, body.encrypt_job_id) or {}
    platform = (body.platform or "").strip() or job.get("platform") or DEFAULT_PLATFORM
    eid = body.encrypt_job_id or job.get("encrypt_job_id") or ""

    def _run(bm, page):
        # ① 卡片还在当前页面上（同一会话内 securityId 才有效）：直接点，不打断列表
        clicked, pos, total = False, -1, 0
        if body.security_id:
            try:
                click = create_adapter(platform, page=bm).click_card(body.security_id)
                clicked, pos, total = click["ok"], click["index"], click["total"]
            except Exception as exc:  # noqa: BLE001
                # 点不到就走下面的"直接打开详情页"，但失败原因要记：
                # 否则每次都走 fallback，没人知道列表点击其实一直是坏的
                tracer.entry("app.py:api_focus", "列表内点击失败，改走详情页",
                             {"exc_type": type(exc).__name__, "exc": str(exc)}, scope="error")
        if clicked:
            result = {"ok": True, "mode": "click", "index": pos, "total": total}
        # ② 不在页面上（列表已刷新/翻页）：用 encryptJobId 直接打开详情页
        elif eid:
            url = f"https://www.zhipin.com/job_detail/{eid}.html"
            bm.evaluate("location.href=" + json.dumps(url))
            _wait_ready(bm, 12)
            result = {"ok": True, "mode": "url", "url": url}
        else:
            return {
                "ok": False,
                "error": "当前页面上找不到这张卡片，且该记录缺少 encryptJobId（旧数据）。重新采集一次即可修复。",
            }

        # ③ 定位后顺手点「立即沟通」，把聊天窗打开（只点按钮，不发消息）
        if body.open_chat:
            result["chat"] = _click_chat(bm)

        # 只切前台，但别插进另一个平台「填招呼语」的真实输入段
        from src.focus_lock import foreground
        with foreground():
            bm.bring_to_front()
        return result

    return _with_browser(_run, platform=platform)


def _default_greeting(job: dict) -> str:
    title = (job.get("title") or "这个岗位").strip()
    skills = [s for s in (job.get("skills") or []) if s][:2]
    if skills:
        return (
            f"您好，我对「{title}」这个岗位很感兴趣。"
            f"我在 {'、'.join(skills)} 方面有实际项目经验，和 JD 里提到的要求比较匹配，"
            f"方便的话想和您进一步聊聊。"
        )
    return f"您好，我对「{title}」这个岗位很感兴趣，方便的话想和您进一步聊聊。"


@app.post("/api/greet")
def api_greet(body: GreetBody):
    if not (body.security_id or body.encrypt_job_id):
        return {"ok": False, "error": "缺少岗位 ID"}
    job = _find_job(body.security_id, body.encrypt_job_id) or {}
    platform = (body.platform or "").strip() or job.get("platform") or DEFAULT_PLATFORM
    text = (body.text or "").strip() or _default_greeting(job)

    def _run(bm, page):
        from src.utils.chat_input import fill_chat_input

        res = fill_chat_input(bm, text)
        if not res.get("ok"):
            return {"ok": False, "error": res.get("reason") or "填充失败"}
        time.sleep(0.5)  # 给平台存草稿留点时间（草稿是 focusout 后异步写的）
        return {"ok": True, "filled": text, "length": res.get("length")}

    return _with_browser(_run, prefer_chat=True, platform=platform)



# ===== AI 筛选 / 招呼语 / 批量填充 =====

class AiScreenBody(BaseModel):
    file: str = ""
    limit: int | None = None
    force: bool = False
    platform: str = ""


class AiFillBody(BaseModel):
    file: str = ""
    browser_type: str | None = None
    platform: str | None = None
    limit: int | None = None
    gap_min: float | None = None   # 留空则用 config.yaml 的 ai.fill_gap_*
    gap_max: float | None = None


class AiGreetingBody(BaseModel):
    file: str = ""
    encrypt_job_id: str = ""
    greeting: str = ""
    platform: str = ""


# 批量填充状态按平台隔离：platform -> fill_id -> state。
# 同平台的填充互斥（一个浏览器窗口只能点一份计划），不同平台可以并行。
_ai_fills: dict[str, dict[str, dict]] = {}
# 每平台最近一次 fill_id，供不带 task_id 的状态查询兜底。
_latest_fill_ids: dict[str, str] = {}


def _fill_state(task_id: str | None = None, platform: str | None = None) -> dict | None:
    """取填充状态。带 task_id 时（唯一）跨平台都能查到；不带时取该平台最近一次。"""
    if task_id:
        for bucket in _ai_fills.values():
            if task_id in bucket:
                return bucket[task_id]
        return None
    plat = platform or DEFAULT_PLATFORM
    fill_id = _latest_fill_ids.get(plat)
    return _ai_fills.get(plat, {}).get(fill_id) if fill_id else None


def _platform_fill_running(platform: str) -> bool:
    """该平台是否有填充在跑。只在同平台内互斥。"""
    return any(state.get("running") for state in _ai_fills.get(platform, {}).values())


def _ai_plan_path(file_name: str, platform: str | None = None) -> str:
    from src.ai.pipeline import plan_path_for
    cfg = get_config("chrome", platform=platform or None)
    out = cfg.get("output_dir", "")
    target = file_name or ""
    if not target:
        files = sorted(glob.glob(os.path.join(out, "jobs_*.json")), reverse=True)
        if not files:
            raise ValueError("还没有采集数据")
        target = os.path.basename(files[0])
    return plan_path_for(os.path.join(out, target))


@app.get("/api/ai/plan")
def api_ai_plan(file: str = "", platform: str | None = None):
    """读取某个采集文件对应的 AI 计划（没跑过就返回 exists=false）。"""
    from src.ai.pipeline import load_plan
    try:
        path = _ai_plan_path(file, platform)
    except ValueError as exc:
        return {"ok": False, "error": str(exc)}
    if not os.path.exists(path):
        return {"ok": True, "exists": False, "file": os.path.basename(path), "items": []}
    try:
        plan = load_plan(path)
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": str(exc)}
    return {"ok": True, "exists": True, "file": os.path.basename(path), **plan}


@app.post("/api/ai/screen")
def api_ai_screen(body: AiScreenBody):
    """对采集文件跑 AI 筛选，生成 ai_plan_*.json。"""
    if session.running:
        return {"ok": False, "error": "采集任务运行中，先停下再筛选"}
    from src.ai.pipeline import build_plan, load_plan
    cfg = get_config("chrome", platform=body.platform or None)
    out = cfg.get("output_dir", "")
    target = body.file
    if not target:
        files = sorted(glob.glob(os.path.join(out, "jobs_*.json")), reverse=True)
        if not files:
            return {"ok": False, "error": "还没有采集数据"}
        target = os.path.basename(files[0])
    src_path = os.path.join(out, target)
    if not os.path.exists(src_path):
        return {"ok": False, "error": f"文件不存在: {target}"}
    try:
        logs: list = []
        build_plan(src_path, limit=body.limit, force=body.force, on_event=logs.append)
        plan = load_plan(_ai_plan_path(target, body.platform))
    except Exception as exc:  # noqa: BLE001
        tracer.entry("app.py:api_ai_screen", "AI 筛选失败", {"error": str(exc)}, scope="error")
        return {"ok": False, "error": str(exc)}
    return {"ok": True, "file": target, "summary": plan.get("summary", {}),
            "items": plan.get("items", []), "log": logs[-40:]}


@app.post("/api/ai/greeting")
def api_ai_greeting(body: AiGreetingBody):
    """保存单条招呼语的编辑。"""
    from src.ai.pipeline import load_plan, save_plan
    try:
        path = _ai_plan_path(body.file, body.platform)
        plan = load_plan(path)
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": str(exc)}
    hit = None
    for it in plan.get("items", []):
        if it.get("encrypt_job_id") == body.encrypt_job_id:
            hit = it
            break
    if not hit:
        return {"ok": False, "error": "计划里没有这条岗位"}
    hit["greeting"] = (body.greeting or "").strip()
    hit["status"] = "planned" if hit["greeting"] else "skip"
    save_plan(plan, path)
    return {"ok": True, "item": hit}


@app.post("/api/ai/fill")
def api_ai_fill(body: AiFillBody):
    """批量填充：逐条点「立即沟通」并把招呼语填进输入框（不发送）。"""
    platform = (body.platform or "").strip() or DEFAULT_PLATFORM
    # 同平台的采集与填充会抢同一个浏览器窗口，必须互斥；不同平台各用各的窗口，允许并行。
    if session.running_for(platform):
        return {"ok": False, "error": f"{_platform_label(platform)}采集任务运行中，先停下再填充"}
    # 「批量填充已在运行」也只在同平台内成立。
    if _platform_fill_running(platform):
        return {"ok": False, "error": f"{_platform_label(platform)}批量填充已在运行"}
    from src.ai.dispatch import dispatch
    from src.ai.pipeline import load_plan, save_plan
    try:
        path = _ai_plan_path(body.file, platform)
        plan = load_plan(path)
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": str(exc)}

    items = [it for it in plan.get("items", [])
             if it.get("status") == "planned" and it.get("dispatch") != "done"]
    if body.limit:
        items = items[:body.limit]
    if not items:
        return {"ok": False, "error": "计划里没有待填充的岗位"}

    fill_id = f"fill-{uuid.uuid4().hex[:10]}"
    state = {"task_id": fill_id, "platform": platform, "running": True, "done": 0,
             "total": len(items), "ok": 0, "failed": 0, "log": [], "error": "",
             "failed_stage": None, "finished": False}
    _ai_fills.setdefault(platform, {})[fill_id] = state
    _latest_fill_ids[platform] = fill_id

    def _run():
        def _log(msg):
            state["log"].append(str(msg)[:200])
            if len(state["log"]) > 200:
                state["log"] = state["log"][-100:]
        try:
            gap = (body.gap_min, body.gap_max) if (body.gap_min and body.gap_max) else None
            params = session.params() or {}
            bt = body.browser_type or params.get("browser_type") or "chrome"
            runtime = get_runtime(platform, bt)
            stats = dispatch(items, browser_type=bt, gap=gap, on_event=_log,
                             tracker=runtime.tracker, platform=platform)
            state["ok"] = stats.get("ok", 0)
            state["failed"] = stats.get("failed", 0)
            from src.ai.pipeline import apply_outcomes
            apply_outcomes(plan, stats)
            save_plan(plan, path)
        except Exception as exc:  # noqa: BLE001
            state["error"] = str(exc)
            state["failed_stage"] = "fill"
            tracer.entry("app.py:api_ai_fill", "批量填充失败", {"error": str(exc)}, scope="error")
        finally:
            state["running"] = False
            state["finished"] = True

    threading.Thread(target=_run, name=f"ai_fill:{fill_id}", daemon=True).start()
    return {"ok": True, "total": len(items), "task_id": fill_id}


@app.get("/api/ai/fill/status")
def api_ai_fill_status(task_id: str | None = None, platform: str | None = None):
    state = _fill_state(task_id, platform)
    if not state:
        # 与历史响应保持一致：ok 是成功条数，不是布尔值
        return {"ok": 0, "task_id": None, "running": False, "done": 0, "total": 0,
                "failed": 0, "log": [], "error": "", "failed_stage": None,
                "finished": False}
    return {"ok": True, **state}


# ── AI 配置（凭据 / 测试连接 / 模型列表）─────────────────────────────────
#
# 读只走 load_ai_config()（唯一入口，三层优先级在里面），写只进加密存储
# secrets.dat —— 不在启动时把明文 key 迁走，也不写回 config.yaml（ADR-0005）。
# **GET 永远不返回 api_key**，只给 has_key：设置页会把响应打进控制台，
# 回传真 key 的泄露路径太多（docs/subsystems/ai-credentials.md）。

# 测试连接 / 拉模型的超时上限。前端会转圈等这两个请求，
# 超过 15 秒再回来对用户已经没有意义了，不如直接报「连不上」。
_AI_HTTP_TIMEOUT = 15

# 拉不到模型列表时统一的提示：前端据此把模型行降级成手填
_MODELS_UNAVAILABLE = "该服务商不提供模型列表"

# 预设服务商的 base_url 不该带这个后缀（client.py 自己拼），带上会得到 404，
# 报错看起来像 key 错了。用户经常整个复制过来，保存和测试前都先摘掉。
_CHAT_COMPLETIONS_SUFFIX = "/chat/completions"

# 文件对话框等人操作，不能像 HTTP 那样 15 秒就放弃；但也不能无限等，
# 否则用户关掉界面后这个子进程会一直挂着。
_PICK_RESUME_TIMEOUT = 120


class AiConfigBody(BaseModel):
    provider: str | None = None
    base_url: str | None = None
    api_key: str | None = None
    model: str | None = None
    ack_privacy: bool | None = None
    clear_key: bool = False


class AiTestBody(BaseModel):
    base_url: str | None = None
    api_key: str | None = None
    model: str | None = None


class AiPromptsBody(BaseModel):
    """提示词保存：``None`` = 这一半不动（空串是「用户清空了」，会被拒绝）。"""
    system: str | None = None
    user: str | None = None


class AiPromptsResetBody(BaseModel):
    part: str = "all"   # system / user / all


class ResumeEntry(BaseModel):
    path: str = ""
    label: str = ""
    keywords: list[str] = []


class AiResumesBody(BaseModel):
    """整表覆盖简历库。``default_resume`` 缺省时保留原默认（失效则取第一条）。"""
    resumes: list[ResumeEntry] = []
    default_resume: str | None = None


def _ai_config_snapshot() -> dict:
    """当前生效的 AI 配置。只走 load_ai_config()，不自己读环境变量 / yaml。"""
    from src.config import load_ai_config
    return load_ai_config()


def _normalize_base_url(url: str | None) -> str:
    """规整 base_url：去首尾空白、去末尾斜杠、去多余的 ``/chat/completions``。"""
    value = (url or "").strip()
    if not value:
        return ""
    value = value.rstrip("/")
    while value.endswith(_CHAT_COMPLETIONS_SUFFIX):
        value = value[: -len(_CHAT_COMPLETIONS_SUFFIX)].rstrip("/")
    return value


def _ai_headers(api_key: str) -> dict:
    headers = {"Content-Type": "application/json"}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    return headers


def _model_names(data) -> list[str]:
    """从 ``/models`` 的响应里取模型名。

    认 OpenAI 的 ``{"data": [{"id": ...}]}``，也认 ``{"models": [...]}`` 和纯数组；
    认不出的形状一律返回空列表（调用方降级成手填，不报错）。
    """
    if isinstance(data, dict):
        rows = data.get("data")
        if rows is None:
            rows = data.get("models")
    else:
        rows = data
    if not isinstance(rows, list):
        return []
    names = []
    for row in rows:
        if isinstance(row, dict):
            name = str(row.get("id") or row.get("name") or "").strip()
        elif isinstance(row, str):
            name = row.strip()
        else:
            name = ""
        if name:
            names.append(name)
    return names


@app.get("/api/ai/config")
def api_ai_config():
    """生效中的 AI 配置。**只回 has_key，绝不回 key 本身**。"""
    from src.utils import secrets_store
    cfg = _ai_config_snapshot()
    return {
        "provider": cfg.get("provider") or "",
        "base_url": cfg.get("base_url") or "",
        "model": cfg.get("model") or "",
        "has_key": bool(cfg.get("api_key")),
        "source": cfg.get("source") or "none",
        "ack_privacy": bool(cfg.get("ack_privacy", False)),
        "secrets_path": secrets_store.secrets_path(),
    }


@app.put("/api/ai/config")
def api_ai_config_save(body: AiConfigBody):
    """保存 AI 配置到加密存储。

    - ``api_key`` 缺省或空串 = **不修改**（表单里 key 位置本来就是空的，
      不能读成「用户删了 key」）；清空必须走显式 ``clear_key: true``
    - 其余字段缺省 = 不修改，传空串 = 清空
    - ``ack_privacy`` 没在这次确认、此前也没确认过 → 400，一个字段都不写

    返回里的 ``source`` 说明这次写进了哪一层（secrets.dat）；生效来源仍以
    ``GET /api/ai/config`` 为准——环境变量层优先级更高，可能盖过这次写入。
    """
    from src.utils import secrets_store
    cfg = _ai_config_snapshot()
    if not (bool(body.ack_privacy) or bool(cfg.get("ack_privacy", False))):
        return JSONResponse(status_code=400,
                            content={"ok": False, "error": "请先确认隐私说明"})

    changes: dict = {"ack_privacy": True}
    if body.provider is not None:
        changes["provider"] = body.provider.strip()
    if body.base_url is not None:
        changes["base_url"] = _normalize_base_url(body.base_url)
    if body.model is not None:
        changes["model"] = body.model.strip()
    typed_key = (body.api_key or "").strip()
    if typed_key:
        changes["api_key"] = typed_key   # 填了新 key 就以新 key 为准
    elif body.clear_key:
        # 只有显式 clear_key 才清空。界面不给入口（ADR-0006），通道留给 CLI 和以后的程序化调用，别当死代码删
        changes["api_key"] = ""

    # update_secrets 只覆盖传进来的字段，没提的沿用已存的值
    secrets_store.update_secrets(changes)
    return {"ok": True, "source": "secrets"}


@app.post("/api/ai/test")
def api_ai_test(body: AiTestBody | None = None):
    """发一条 ``max_tokens=1`` 的 chat 探活，返回延迟。

    401/403 是密钥问题（前端提示「密钥无效」），连不上 / 超时是网络问题。
    **两种都返回 HTTP 200**：这是「设置页的一次尝试」，不是服务端故障，
    用 ``ok`` + ``error_type`` 表达结果，别让前端把 500 当全局错误弹出来。
    """
    body = body or AiTestBody()
    cfg = _ai_config_snapshot()
    base_url = _normalize_base_url(body.base_url) or _normalize_base_url(cfg.get("base_url"))
    api_key = (body.api_key or "").strip() or (cfg.get("api_key") or "")
    model = (body.model or "").strip() or (cfg.get("model") or "")
    if not base_url:
        return {"ok": False, "error_type": "config", "error": "请先填写 Base URL"}
    if not model:
        return {"ok": False, "error_type": "config", "error": "请先填写模型名"}

    payload = {"model": model, "messages": [{"role": "user", "content": "hi"}],
               "max_tokens": 1}
    started = time.perf_counter()
    try:
        resp = requests.post(base_url + "/chat/completions", headers=_ai_headers(api_key),
                             json=payload, timeout=_AI_HTTP_TIMEOUT)
    except requests.Timeout:
        return {"ok": False, "error_type": "network",
                "error": f"连接超时（{_AI_HTTP_TIMEOUT} 秒）"}
    except requests.RequestException as exc:
        return {"ok": False, "error_type": "network", "error": f"连不上 {base_url}：{exc}"}
    latency_ms = int((time.perf_counter() - started) * 1000)
    if resp.status_code in (401, 403):
        return {"ok": False, "error_type": "auth", "error": "密钥无效"}
    if resp.status_code >= 400:
        # 404 多半是地址多了后缀或模型名不对，把两者带上，否则用户只能猜
        return {"ok": False, "error_type": "http",
                "error": f"HTTP {resp.status_code}：{resp.text[:160]}"
                         f"（模型 {model}，地址 {base_url}）"}
    return {"ok": True, "latency_ms": latency_ms, "model": model}


@app.get("/api/ai/models")
def api_ai_models(base_url: str | None = None):
    """拉 ``{base_url}/models``，模型名按字母序返回。

    有些代理不实现 ``/models``（chat 却是好的），所以**拉不到一律返回空数组 +
    HTTP 200**，让前端把「获取模型」降级成手填，绝不 500。

    只接受 ``base_url`` 覆盖：密钥不进 query string（会留在访问日志和浏览器
    历史里），也不回传——要用别的 key 请先保存再用当前生效配置拉列表。
    """
    cfg = _ai_config_snapshot()
    target = _normalize_base_url(base_url) or _normalize_base_url(cfg.get("base_url"))
    if not target:
        return {"ok": False, "models": [], "error": "请先填写 Base URL"}
    try:
        resp = requests.get(target + "/models", headers=_ai_headers(cfg.get("api_key") or ""),
                            timeout=_AI_HTTP_TIMEOUT)
    except requests.RequestException:
        return {"ok": False, "models": [], "error": _MODELS_UNAVAILABLE}
    if resp.status_code >= 400:
        return {"ok": False, "models": [], "error": _MODELS_UNAVAILABLE}
    try:
        data = resp.json()
    except Exception:  # noqa: BLE001 - 返回的不是 JSON（HTML 错误页之类）
        return {"ok": False, "models": [], "error": _MODELS_UNAVAILABLE}
    models = sorted(set(_model_names(data)))
    if not models:
        return {"ok": False, "models": [], "error": _MODELS_UNAVAILABLE}
    return {"ok": True, "models": models}


# ── 提示词（默认值在代码里，覆盖在 prompts/*.md）─────────────────────────

@app.get("/api/ai/prompts")
def api_ai_prompts():
    """当前**生效**的提示词：有覆盖给覆盖，没有给默认值。

    界面直接把它填进编辑框，所以不能只返回覆盖文件的内容（那会是空字符串）。
    ``is_custom_*`` 说明这一半是不是被改过，「恢复默认」按钮靠它决定是否可点。
    """
    from src.ai import prompts
    return prompts.snapshot()


@app.put("/api/ai/prompts")
def api_ai_prompts_save(body: AiPromptsBody):
    """保存提示词。校验不过返回 400 + ``errors``，一个文件都不写。

    占位符校验放在 ``src/ai/prompts.py`` 里（``string.Formatter().parse()``
    找真实字段名）：缺 ``{resume}`` 或多一个字段，都会在筛选跑到一半时
    抛 ``KeyError``，报错位置离原因很远。
    """
    from src.ai import prompts
    if body.system is None and body.user is None:
        return JSONResponse(status_code=400,
                            content={"ok": False, "errors": ["system 和 user 至少要给一个"]})
    result = prompts.save_prompts(system=body.system, user=body.user)
    if not result["ok"]:
        return JSONResponse(status_code=400, content={"ok": False, "errors": result["errors"]})
    return {"ok": True, **prompts.snapshot()}


@app.post("/api/ai/prompts/reset")
def api_ai_prompts_reset(body: AiPromptsResetBody | None = None):
    """恢复默认 = 删掉覆盖文件（不是写一份默认文本进去）。"""
    from src.ai import prompts
    part = ((body.part if body else "") or "all").strip()
    result = prompts.reset_prompts(part)
    if not result["ok"]:
        return JSONResponse(status_code=400, content={"ok": False, "errors": result["errors"]})
    return {"ok": True, "removed": result["removed"], **prompts.snapshot()}


# ── 简历库（路径引用，不复制文件）─────────────────────────────────────────

def _resume_rows(ai_cfg: dict) -> tuple[list, str]:
    """简历库 → 列表行 + 生效的默认标签。``exists`` 每次现查，不缓存。"""
    entries = [e for e in (ai_cfg.get("resumes") or []) if e.get("path")]
    labels = [(e.get("label") or "") for e in entries]
    default = (ai_cfg.get("default_resume") or "").strip()
    if default not in labels:
        # 配置里的默认标签不在列表里（删了那条 / 改了名）：与 ResumeLibrary 一致，取第一条
        default = labels[0] if labels else ""
    rows = [{
        "path": e.get("path") or "",
        "label": e.get("label") or "",
        "keywords": e.get("keywords") or [],
        "is_default": (e.get("label") or "") == default,
        "exists": os.path.exists(e.get("path") or ""),
    } for e in entries]
    return rows, default


class ResumeUploadResult(BaseModel):
    ok: bool = True
    cancelled: bool = False
    error: str = ""
    entry: dict | None = None
    needs_text: bool = False
    chars: int = 0


class ResumeTextBody(BaseModel):
    path: str = ""
    text: str = ""


@app.post("/api/ai/resume/upload")
def api_ai_resume_upload():
    """上传简历 PDF：复制进简历目录、抽文本，并加进简历库。

    抽不出文本（扫描件）不报错，``needs_text: true`` 让界面提示用户手填 ——
    附件能发、AI 评分却拿不到简历内容，那是半坏状态，必须明确告知。
    """
    from src.ai import resume_store
    from src.config import save_ai_resumes

    path = _pick_file("选择简历 PDF", "PDF|*.pdf|所有文件|*.*")
    if not path:
        return ResumeUploadResult(cancelled=True)

    try:
        stored = resume_store.store(path)
    except resume_store.ResumeStoreError as exc:
        return ResumeUploadResult(ok=False, error=str(exc))

    rows, default = _resume_rows(_ai_config_snapshot())
    label = stored["label"]
    # 同名简历再传一次 = 更新内容，不该在库里堆两条
    rows = [r for r in rows if str(r.get("label") or "") != label]
    rows.append({"label": label, "path": stored["path"], "keywords": []})
    if not save_ai_resumes(rows, default or label):
        return ResumeUploadResult(ok=False, error="写入简历库失败")

    return ResumeUploadResult(entry={"label": label, "path": stored["path"],
                                     "keywords": []},
                              needs_text=stored["needs_text"], chars=stored["chars"])


@app.post("/api/ai/resume/text")
def api_ai_resume_text(body: ResumeTextBody):
    """手填简历文本（扫描件 PDF 的兜底）。只写到简历目录里的同名 .txt。"""
    from src.ai import resume_store

    try:
        out = resume_store.save_text(body.path, body.text)
    except resume_store.ResumeStoreError as exc:
        return {"ok": False, "error": str(exc)}
    return {"ok": True, **out}


@app.get("/api/ai/resumes")
def api_ai_resumes():
    """简历库列表。``exists: false`` 就是路径失效，界面要能看出来。"""
    rows, default = _resume_rows(_ai_config_snapshot())
    return {"ok": True, "resumes": rows, "default_resume": default}


@app.put("/api/ai/resumes")
def api_ai_resumes_save(body: AiResumesBody):
    """整表覆盖简历库，写回 ``config.yaml`` 的 ``ai`` 段。

    不存在的路径**允许保存**（用户常常先录进去再放文件），只是列表里标
    ``exists: false``。标签重复直接拒绝：标签是路由的键，重复了不知道该用哪份。
    """
    from src.config import save_ai_resumes
    entries = [_dump(e) for e in body.resumes]
    errors: list[str] = []
    seen: set[str] = set()
    for i, entry in enumerate(entries, 1):
        label = (entry.get("label") or "").strip()
        path = (entry.get("path") or "").strip()
        if not path:
            errors.append(f"第 {i} 条没有填路径")
            continue
        label = label or os.path.basename(path)
        entry["label"], entry["path"] = label, path
        if label in seen:
            errors.append(f"标签「{label}」重复了，请改成不同的名字")
        seen.add(label)
    if errors:
        return JSONResponse(status_code=400, content={"ok": False, "errors": errors})
    if not save_ai_resumes(entries, body.default_resume):
        return JSONResponse(status_code=500,
                            content={"ok": False, "error": "写入 config.yaml 失败"})
    rows, default = _resume_rows(_ai_config_snapshot())
    return {"ok": True, "resumes": rows, "default_resume": default}


# 文件对话框：**不能用 tkinter**。这个接口跑在 FastAPI 的线程池里，tkinter 要求
# 主线程，跨线程调直接崩。起一次性子进程跑 PowerShell 的 OpenFileDialog，拿 stdout。
# ``Form.ShowInTaskbar=False + TopMost`` 做父窗口：子进程没有控制台，没有 owner 的
# 对话框可能开在别的窗口后面，用户会以为按钮没反应。
_PICK_RESUME_PS = r"""
# 中文 Windows 的控制台代码页是 GBK，不设成 UTF-8 的话路径里的中文回到 Python
# 就是乱码，os.path.exists 直接 False（踩过一次：返回的路径明明是存在的文件）。
try { [Console]::OutputEncoding = New-Object System.Text.UTF8Encoding $false } catch {}
Add-Type -AssemblyName System.Windows.Forms
$owner = New-Object System.Windows.Forms.Form
$owner.Text = 'pick'
$owner.ShowInTaskbar = $false
$owner.TopMost = $true
$owner.WindowState = 'Minimized'
$owner.Show()
$f = New-Object System.Windows.Forms.OpenFileDialog
$f.Title = '选择简历文件'
$f.Filter = 'Markdown/文本|*.md;*.txt|所有文件|*.*'
$f.CheckFileExists = $true
# 前缀当哨兵：PowerShell 偶尔会往 stdout 里塞别的行（警告、进度），
# 只认带前缀的那行，别把警告当路径返回。
if ($f.ShowDialog($owner) -eq 'OK') { [Console]::Out.Write("PICKED`t" + $f.FileName) }
$owner.Close()
"""

_PICK_RESUME_MARK = "PICKED\t"


def _decode_console_output(raw: bytes) -> str:
    """解 PowerShell 的 stdout。

    脚本里已经设了 UTF-8，但换成别的 shell / 受限环境时可能设不上，
    所以按 UTF-8 → 系统 ANSI 编码兜底，最后一档用替换字符（路径不再可逆，
    但至少不会抛异常把接口打成 500）。
    """
    if not raw:
        return ""
    # 顺序有讲究：
    #   1. utf-8-sig —— 脚本里已经设了 UTF-8，正常路径走这个
    #   2. gbk       —— 设不上时中文 Windows 的控制台默认代码页是 936
    #   3. locale    —— 其他语言的系统（英文 Windows 是 cp1252，Linux 是 UTF-8）
    # 之前这里第二档直接用 locale.getpreferredencoding()，在 UTF-8 环境
    # （CI、英文 Windows）下解不了 GBK 字节，会把路径解成乱码——
    # 而它只在中文 Windows 上碰巧是对的，属于"本机绿、别处错"。
    candidates = ["utf-8-sig", "gbk", locale.getpreferredencoding(False)]
    for encoding in dict.fromkeys(candidates):  # 去重且保序
        try:
            return raw.decode(encoding)
        except (UnicodeDecodeError, LookupError):
            continue
    return raw.decode("utf-8", "replace")


def parse_pick_resume_output(raw: bytes) -> str:
    """从 PowerShell 的 stdout 里取回选中的路径；取消 / 空输出返回 ""。"""
    for line in _decode_console_output(raw).splitlines():
        if line.startswith(_PICK_RESUME_MARK):
            return line[len(_PICK_RESUME_MARK):].strip()
    return ""


@app.post("/api/ai/pick-resume")
def api_ai_pick_resume():
    """弹 Windows 原生文件对话框选简历，只回路径（不读内容、不复制文件）。

    取消 / 关掉对话框 / 超时都返回 ``{"cancelled": true}``：这是用户的选择，
    不是错误，别让界面弹红框。
    """
    import subprocess
    import sys
    if sys.platform != "win32":
        return {"ok": False, "error": "只有 Windows 支持系统文件对话框，请直接填写路径"}
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    try:
        proc = subprocess.run(
            ["powershell", "-NoProfile", "-STA", "-Command", _PICK_RESUME_PS],
            capture_output=True, timeout=_PICK_RESUME_TIMEOUT, creationflags=flags,
        )
    except subprocess.TimeoutExpired:
        tracer.entry("app.py:api_ai_pick_resume", "文件对话框超时",
                     {"timeout": _PICK_RESUME_TIMEOUT}, scope="error")
        return {"cancelled": True}
    except OSError as exc:
        tracer.entry("app.py:api_ai_pick_resume", "起 PowerShell 失败", {"error": str(exc)},
                     scope="error")
        return {"ok": False, "error": f"打不开文件对话框：{exc}"}
    path = parse_pick_resume_output(proc.stdout or b"")
    if not path:
        return {"cancelled": True}
    return {"ok": True, "path": path, "exists": os.path.exists(path)}


@app.get("/review")
def api_review_page():
    """复核队列页面（不依赖 Vue 构建产物）。"""
    page_path = pathlib.Path(__file__).resolve().parent / "review.html"
    try:
        with open(page_path, "r", encoding="utf-8") as f:
            return HTMLResponse(content=f.read())
    except Exception:
        return HTMLResponse(content="<h1>review.html not found</h1>", status_code=404)


# ── 邮件草稿预览（P3：只生成 + 只读预览，发送在 P4） ─────────────────────

# 示例数据只用于让复核页把字段都显示出来，不代表真实岗位。
# 仓库会公开分享，示例里不能写作者的真实姓名、真实邮箱或本机路径。
_SAMPLE_EMAIL_NOTE = {
    "note_id": "sample-note-001",
    "to": "hr@example.com",
    "title": "AI 应用后端工程师（Agent / RAG）",
    "company": "某 AI 创业公司",
    "text": "我们在招聘 AI 应用后端工程师，主要负责 Agent 与 RAG 应用，"
            "要求熟悉 Python、FastAPI，有向量检索和后端服务经验。",
    "links": {"video": "https://example.com/video/demo-agent"},
    "attachments": [],
    "meta": {"base": "上海", "source": "xhs"},
}
_PLACEHOLDER_RESUME = "C:/path/to/resume.pdf"
_PLACEHOLDER_SENDER = "示例用户"
_PLACEHOLDER_GITHUB = "https://github.com/example"


def _preview_email_inputs() -> tuple[str, dict]:
    """示例草稿用的简历路径与发件人配置。

    优先读用户自己的 ``config.yaml``：``ai.resumes`` 的默认项、否则首项，
    最后回落到 ``ai.resume_path``；只取 ``.pdf``，因为邮件附件只收 PDF
    （ADR-0009），配置里的 md 简历不能当附件。署名与 GitHub 取 ``email`` 段。
    任何一项读不到就用纯占位符，不把作者的个人信息写进公开代码。
    """
    try:
        ai_cfg = load_ai_config()
    except Exception as exc:  # noqa: BLE001 - 配置文件是外部输入，失败必须降级
        tracer.entry("app.py:_preview_email_inputs", "读取简历配置失败，改用占位路径",
                     {"error": str(exc)}, scope="error")
        ai_cfg = {}
    try:
        email_cfg = load_email_config()
    except Exception as exc:  # noqa: BLE001
        tracer.entry("app.py:_preview_email_inputs", "读取邮件配置失败，改用占位署名",
                     {"error": str(exc)}, scope="error")
        email_cfg = {}

    default_label = str(ai_cfg.get("default_resume") or "")
    entries = [e for e in (ai_cfg.get("resumes") or [])
               if isinstance(e, dict) and str(e.get("path") or "").strip()]
    entries.sort(key=lambda e: str(e.get("label") or "") != default_label)
    candidates = [str(e.get("path") or "").strip() for e in entries]
    candidates.append(str(ai_cfg.get("resume_path") or "").strip())
    resume = next((p for p in candidates if p.lower().endswith(".pdf")), "")

    cfg = {
        "sender_name": email_cfg.get("sender_name") or _PLACEHOLDER_SENDER,
        "github": email_cfg.get("github") or _PLACEHOLDER_GITHUB,
    }
    return resume or _PLACEHOLDER_RESUME, cfg


@app.get("/api/email/preview")
def api_email_preview(file: str = "", job_id: str = "", platform: str = ""):
    """邮件草稿预览：给了岗位就生成真实草稿，否则给示例。

    P5 起复核页会传 ``file`` + ``job_id`` 看真实草稿（只生成，不发送）；
    三个参数缺任何一个都退回示例，让前端在还没选岗位时也能把字段渲染出来。
    """
    if file.strip() and job_id.strip() and platform.strip():
        try:
            jobs = _load_email_jobs(file, platform)
            job = _find_email_job(jobs, job_id.strip())
            if job is None:
                return {"ok": False, "error": "采集文件里没有这条岗位", "sample": False}
            openings = _email_openings(file, platform)
            draft = draft_for_job(job, load_ai_config(), load_email_config(),
                                  opening=openings.get(job_id.strip(), ""))
        except ValueError as exc:
            return {"ok": False, "error": str(exc), "sample": False}
        return {
            "ok": bool(draft.get("ok")),
            "draft": draft,
            "warnings": draft.get("warnings") or [],
            "sample": False,
            # 前端发完要跳邮箱页；哪个邮箱由配置的 user 域名决定，不能让前端写死。
            "mailbox_url": load_email_config().get("mailbox_url") or "",
        }

    resume, cfg = _preview_email_inputs()
    draft = build_draft(_SAMPLE_EMAIL_NOTE, resume, cfg)
    result = dict(draft)
    result["sample"] = True
    result["send_available"] = False
    result["mailbox_url"] = (cfg or {}).get("mailbox_url") or ""
    return result


# ── 邮件发送（P5：预览真实草稿 / 后台批量发送 / 进度事件）─────────────────
#
# 批量发送必须放在后台线程：``min_interval`` 默认 60 秒，10 封信要 10 分钟，
# 一个 HTTP 请求撑不了那么久。线程在两次真实发送之间 sleep，让 guard 的
# ``too_soon`` 规则不会把后面的信全拒掉；单封失败只记一条结果，不拖垮整批。

_email_sends: dict[str, dict] = {}
_latest_email_send_id: str | None = None
_email_events: "queue.Queue[dict]" = queue.Queue()


class EmailSendBody(BaseModel):
    file: str = ""
    platform: str = ""
    job_ids: list[str] = []
    dry_run: bool = False


def _email_output_dir(platform: str) -> str:
    cfg = get_config("chrome", platform=platform or None)
    return cfg.get("output_dir", "")


def _email_jobs_path(file_name: str, platform: str) -> str:
    """采集文件路径；``ai_plan_*`` 会映射回同批的 ``jobs_*``。

    复核页拿到的是 AI 计划文件名，但岗位原始数据在采集文件里。
    """
    out = _email_output_dir(platform)
    name = os.path.basename(str(file_name or "").strip())
    if name.startswith("ai_plan_"):
        name = "jobs_" + name[len("ai_plan_"):]
    if not name:
        files = sorted(glob.glob(os.path.join(out, "jobs_*.json")), reverse=True)
        if not files:
            raise ValueError("还没有采集数据")
        name = os.path.basename(files[0])
    path = os.path.join(out, name)
    if not os.path.exists(path):
        raise ValueError(f"采集文件不存在: {name}")
    return path


def _email_openings(file_name: str, platform: str) -> dict[str, str]:
    """从同批 AI 计划里取「AI 写的开场段」，按岗位 id 建索引。

    评分阶段模型已经为每条岗位写了开场段（邮件通道下是正文第一段）。
    不走这里的话，正文只能退回关键词摘要，读起来像群发模板。
    计划文件缺失或损坏时返回空字典，不阻断发送。
    """
    out = _email_output_dir(platform)
    name = os.path.basename(str(file_name or "").strip())
    if name.startswith("jobs_"):
        name = "ai_plan_" + name[len("jobs_"):]
    if not name:
        return {}
    path = os.path.join(out, name)
    if not os.path.exists(path):
        return {}
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, json.JSONDecodeError):
        tracer.entry("app.py:_email_openings", "计划文件读取失败", {"file": name}, scope="error")
        return {}
    # 计划文件里叫 items（不是 jobs）；兼容两种写法，别只认一个
    items = (data.get("items") or data.get("jobs")) if isinstance(data, dict) else data
    if not isinstance(items, list):
        return {}
    openings: dict[str, str] = {}
    for item in items:
        if not isinstance(item, dict):
            continue
        jid = str(item.get("encrypt_job_id") or item.get("security_id") or item.get("job_id") or "")
        greeting = str(item.get("greeting") or "").strip()
        if jid and greeting:
            openings[jid] = greeting
    return openings


def _load_email_jobs(file_name: str, platform: str) -> list[dict]:
    path = _email_jobs_path(file_name, platform)
    with open(path, "r", encoding="utf-8") as f:
        data = json.load(f)
    return [item for item in data if isinstance(item, dict)] if isinstance(data, list) else []


def _find_email_job(jobs: list[dict], job_id: str) -> dict | None:
    """按 ``encrypt_job_id`` 找；兼容直接用数字 ``job_id`` 的采集数据。"""
    for job in jobs:
        if str(job.get("encrypt_job_id") or "") == job_id:
            return job
        if str(job.get("job_id") or "") == job_id:
            return job
    return None


def _drain_email_events() -> list[dict]:
    """取走队列里所有待转发的邮件事件。"""
    events: list[dict] = []
    while True:
        try:
            events.append(_email_events.get_nowait())
        except queue.Empty:
            return events


def _email_send_state(task_id: str | None = None) -> dict | None:
    return _email_sends.get(task_id or _latest_email_send_id or "")


def _mark_applied(platform: str, job: dict, to: str, now) -> None:
    """发送成功后把岗位标成「已投」。失败只留痕，不影响发送结果。"""
    try:
        key = track_key(str(job.get("security_id") or ""),
                        str(job.get("encrypt_job_id") or ""))
        if not key:
            return
        runtime = get_runtime(platform or None)
        record = dict(runtime.tracker.get(key) or {})
        record.update({
            "status": "applied",
            "note": record.get("note") or f"邮件已发 {to}（{now.strftime('%Y-%m-%d %H:%M')}）",
            "sent_to": to,
            "sent_at": now.isoformat(timespec="seconds"),
        })
        runtime.tracker.update(key, record)
    except Exception as exc:  # noqa: BLE001
        tracer.entry("app.py:_mark_applied", "标记已投失败", {"to": to, "error": str(exc)},
                     scope="error")


def _dedupe_history(rows: list) -> list:
    """按 (收件人, 时间) 去重。

    批量里每封信有两份记录：``record_sent`` 落盘的那份，和内存 ``batch_history`` 那份。
    两份都要留着（一份保证重启后还在，一份保证同批内立刻互相看得见），
    但闸门统计当天发送数时不能重复计数，否则发到第 6 封就被 daily_limit 误拦。
    """
    seen: set[tuple[str, str]] = set()
    out: list = []
    for row in rows or []:
        if not isinstance(row, dict):
            continue
        key = (str(row.get("to") or "").strip().lower(), str(row.get("at") or ""))
        if key in seen:
            continue
        seen.add(key)
        out.append(row)
    return out


def _run_email_batch(state: dict, items: list, ai_cfg: dict, email_cfg: dict) -> None:
    """后台批量发送。每个 item 是 (job_id, job)。"""
    try:
        gap = int(email_cfg.get("min_interval") or 0)
    except (TypeError, ValueError):
        gap = 0
    gap = max(gap, 0)

    # 整批读一次开场段，别每封都读文件
    openings = _email_openings(state.get("file") or "", state.get("platform") or "")
    sent_attempts = 0
    # 同批内必须互相看得见：load_history() 只反映批次开始前的磁盘状态，
    # dry_run 根本不落盘，真实发送也受文件写入时序影响 —— 只靠它会让同一批里
    # 发给同一个 HR 的多封信全部放行，正好是最该避免的骚扰模式。
    batch_history: list[dict] = []
    # dry_run 不真发、也不 sleep，若照真实时钟算，第二封起必然撞 min_interval，
    # 试运行就永远只能测出第一封。用虚拟时钟按 gap 往前推，模拟真实节奏。
    virtual_offset = 0
    try:
        for idx, (jid, job) in enumerate(items, 1):
            try:
                draft = draft_for_job(job, ai_cfg, email_cfg,
                                      opening=openings.get(jid, ""))
                if not draft.get("ok"):
                    result = {"job_id": jid, "ok": False, "reason": "draft_invalid"}
                else:
                    # 必须先等够间隔再判闸门。反过来的话第二封会立刻撞 min_interval，
                    # 被 too_soon 拒掉，那句 sleep 永远走不到 —— 批量只能发出第一封。
                    if not state["dry_run"] and sent_attempts and gap > 0:
                        time.sleep(gap + 0.5)
                    now = datetime.now() + timedelta(seconds=virtual_offset)
                    gate = check_send(draft, _dedupe_history(load_history() + batch_history),
                                      email_cfg, now)
                    if not gate.get("ok"):
                        result = {"job_id": jid, "ok": False, "reason": gate.get("reason")}
                    elif state["dry_run"]:
                        # 试运行只过闸门，不发信、不落盘、不 sleep。
                        # 但本批历史要记，否则同批重复地址测不出来。
                        batch_history.append({"at": now.isoformat(),
                                              "to": draft.get("to"), "ok": True,
                                              "category": ""})
                        virtual_offset += gap
                        result = {"job_id": jid, "ok": True, "reason": "ok"}
                    else:
                        sent_attempts += 1
                        out = send_mail(draft, email_cfg)
                        # 失败也记：闸门靠历史判断重复投递与当天限额
                        # 和 batch_history 用同一个 now：两份记录要能被去重认出来
                        record_sent(draft, out, now=now)
                        # 内存里也留一份：record_sent 写盘失败时同批去重仍然有效，
                        # 闸门统计前会按 (收件人, 时间) 去重，不会算两遍
                        batch_history.append({"at": now.isoformat(),
                                              "to": draft.get("to"),
                                              "ok": bool(out.get("ok")),
                                              "category": str(out.get("category") or "")})
                        if out.get("ok"):
                            # 发成功就把岗位标成「已投」，省得人再去复核页点一遍 A。
                            # 只改状态不动 note，人自己写的备注不能被覆盖。
                            _mark_applied(state.get("platform") or "", job,
                                          str(draft.get("to") or ""), now)
                        # 真实发送不再往 batch_history 里塞一份：record_sent 已经即时落盘，
                        # 下一轮的 load_history() 就看得见。两处都记会让同一封信算两遍，
                        # 今天发到第 6 封时计数就到 12，第 7 封被 daily_limit 误拦。
                        # batch_history 只服务于 dry_run（不落盘，只能靠内存）。
                        result = {
                            "job_id": jid,
                            "ok": bool(out.get("ok")),
                            "reason": str(out.get("reason") or ("ok" if out.get("ok") else "failed")),
                        }
            except Exception as exc:  # noqa: BLE001 - 一封出错不能拖垮整批
                result = {"job_id": jid, "ok": False, "reason": "internal_error"}
                tracer.entry("app.py:_run_email_batch", "单封邮件处理失败",
                             {"job_id": jid, "error": str(exc)}, scope="error")

            state["done"] += 1
            if result["ok"] and not state["dry_run"]:
                state["sent"] += 1
            elif not result["ok"]:
                state["failed"] += 1
            state["results"].append(result)
            _email_events.put({
                "type": "email-send",
                "task_id": state["task_id"],
                # 带上批次真实平台：前端 handleEvent 缺 platform 时会拿当前
                # 选中平台 ensureTask，造出一个不存在的幽灵任务。
                "platform": state.get("platform") or DEFAULT_PLATFORM,
                "index": idx,
                "total": state["total"],
                "job_id": jid,
                "ok": result["ok"],
                "reason": result["reason"],
            })
    finally:
        state["running"] = False
        state["finished"] = True


@app.post("/api/email/send")
def api_email_send(body: EmailSendBody):
    """批量发送：起后台线程逐封过闸门并发送，立即返回 task_id。"""
    global _latest_email_send_id

    platform = (body.platform or "").strip() or DEFAULT_PLATFORM
    if any(state.get("running") for state in _email_sends.values()):
        return {"ok": False, "error": "已有批量发送在运行"}
    if not body.job_ids:
        return {"ok": False, "error": "没有选择岗位"}
    try:
        jobs = _load_email_jobs(body.file, platform)
    except ValueError as exc:
        return {"ok": False, "error": str(exc)}

    queued: list[tuple[str, dict]] = []
    skipped: list[dict] = []
    for jid in body.job_ids:
        job = _find_email_job(jobs, jid)
        if job is None:
            skipped.append({"job_id": jid, "reason": "job_not_found"})
            continue
        contacts = job.get("contacts")
        contacts = contacts if isinstance(contacts, dict) else {}
        if not str(contacts.get("email") or "").strip():
            skipped.append({"job_id": jid, "reason": "no_recipient"})
            continue
        queued.append((jid, job))

    if not queued:
        return {"ok": False, "error": "没有可发送的岗位", "skipped": skipped}

    task_id = f"e{uuid.uuid4().hex[:8]}"
    state = {
        "task_id": task_id,
        "running": True,
        "dry_run": body.dry_run,
        # 批量里要用它们去同批 AI 计划里取开场段
        "file": body.file,
        "platform": platform,
        "total": len(queued),
        "done": 0,
        "sent": 0,
        "failed": 0,
        "results": [],
        "error": "",
        "finished": False,
        "thread": None,
    }
    _email_sends[task_id] = state
    _latest_email_send_id = task_id

    # 配置只读一次：批量过程中用户改配置不应该影响正在跑的这批
    ai_cfg = load_ai_config()
    email_cfg = load_email_config()

    thread = threading.Thread(
        target=_run_email_batch,
        args=(state, queued, ai_cfg, email_cfg),
        name=f"email_send:{task_id}",
        daemon=True,
    )
    state["thread"] = thread
    thread.start()
    return {"ok": True, "task_id": task_id, "queued": len(queued), "skipped": skipped}


@app.get("/api/email/status")
def api_email_status(task_id: str | None = None):
    """批量发送进度。不返回线程对象。"""
    state = _email_send_state(task_id)
    if not state:
        return {"running": False, "total": 0, "done": 0, "sent": 0, "failed": 0,
                "results": [], "dry_run": False}
    return {
        "running": state["running"],
        "total": state["total"],
        "done": state["done"],
        "sent": state["sent"],
        "failed": state["failed"],
        "results": state["results"],
        "dry_run": state["dry_run"],
        # 与 email-send 事件同源的真实平台，前端恢复/对账时不用猜
        "platform": state.get("platform") or DEFAULT_PLATFORM,
    }



# ── 投递统计 ────────────────────────────────────────────────────────────

@app.get("/api/stats")
def api_stats(range: str = "7d", platform: str = "all"):
    """投递统计的聚合数据。

    分桶在服务端做完，前端只画图。range 取 today / 24h / 7d / 30d / all，
    platform 取 all / boss / zhaopin。
    """
    from src.storage import events
    from src.storage.stats import RANGES, aggregate

    range_key = range if range in RANGES else "7d"
    platform_key = (platform or "all").strip() or "all"

    try:
        rows = events.load()
    except Exception as exc:  # noqa: BLE001
        tracer.entry("app.py:api_stats", "读取事件流失败", {"error": str(exc)}, scope="error")
        rows = []

    try:
        data = aggregate(rows, range_key=range_key, platform=platform_key)
    except Exception as exc:  # noqa: BLE001
        tracer.entry("app.py:api_stats", "统计聚合失败", {"error": str(exc)}, scope="error")
        return {"ok": False, "error": str(exc)}

    data["ok"] = True
    data["bad_lines"] = getattr(rows, "bad_lines", 0)
    return data


@app.get("/stats")
def api_stats_page():
    """投递统计页面（不依赖 Vue 构建产物）。"""
    page_path = pathlib.Path(__file__).resolve().parent / "stats.html"
    try:
        with open(page_path, "r", encoding="utf-8") as f:
            return HTMLResponse(content=f.read())
    except Exception:
        return HTMLResponse(content="<h1>stats.html not found</h1>", status_code=404)


# ── 邮件设置（界面配置，ADR-0010）────────────────────────────────────────
#
# 只做「读写配置 + 测连 + 选附件」四件事。发信仍然走 /api/email/send。
# 授权码只进加密存储 secrets.dat；其余键进 config.yaml 的 email 段。
# **GET 永远不回传授权码**，只给 has_password。

_EMAIL_PICK_TIMEOUT = 120

# 文件对话框的 PowerShell 脚本：与 pick-resume 同一套写法（隐藏控制台 + TopMost
# owner 窗口），只是标题和过滤器不同。
_PICK_FILE_PS = r"""
try { [Console]::OutputEncoding = New-Object System.Text.UTF8Encoding $false } catch {}
Add-Type -AssemblyName System.Windows.Forms
$owner = New-Object System.Windows.Forms.Form
$owner.Text = 'pick'
$owner.ShowInTaskbar = $false
$owner.TopMost = $true
$owner.WindowState = 'Minimized'
$owner.Show()
$f = New-Object System.Windows.Forms.OpenFileDialog
$f.Title = '__TITLE__'
$f.Filter = '__FILTER__'
$f.CheckFileExists = $true
if ($f.ShowDialog($owner) -eq [System.Windows.Forms.DialogResult]::OK) {
  Write-Output ("PICKED`t" + $f.FileName)
}
$owner.Close()
"""


def _pick_file(title: str, filt: str) -> str:
    """弹系统文件对话框，返回选中的路径；取消 / 超时 / 失败都返回空串。

    取消不是错误 —— 调用方据此回 ``cancelled: true``，别让界面弹红框。
    """
    import subprocess
    import sys

    if sys.platform != "win32":
        return ""
    script = _PICK_FILE_PS.replace("__TITLE__", title).replace("__FILTER__", filt)
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    try:
        proc = subprocess.run(["powershell", "-NoProfile", "-STA", "-Command", script],
                              capture_output=True, timeout=_EMAIL_PICK_TIMEOUT,
                              creationflags=flags)
    except (subprocess.TimeoutExpired, OSError) as exc:
        tracer.entry("app.py:_pick_file", "文件对话框失败",
                     {"title": title, "error": str(exc)}, scope="error")
        return ""
    return parse_pick_resume_output(proc.stdout or b"")


class EmailSettingsBody(BaseModel):
    """保存邮件设置。``password`` 为 None = 不改（不是「清空」）。"""
    user: str | None = None
    sender_name: str | None = None
    github: str | None = None
    host: str | None = None
    port: int | None = None
    use_tls: bool | None = None
    password: str | None = None
    test: bool = True


class EmailTestBody(BaseModel):
    user: str | None = None
    password: str | None = None
    host: str | None = None
    port: int | None = None
    use_tls: bool | None = None


class EmailAttachmentBody(BaseModel):
    kind: str = ""


def _email_attachment_state(path: str) -> dict:
    from src.email import attachments as att

    info = att.describe(path)
    info["kind"] = ""
    return info


@app.get("/api/email/settings")
def api_email_settings():
    """界面读配置。授权码只报「有没有」，绝不回传。"""
    from src.config import load_email_config
    from src.email import attachments as att
    from src.email import providers
    from src.utils import secrets_store

    cfg = load_email_config()
    env_keys = [k for k in ("BOSS_SMTP_HOST", "BOSS_SMTP_USER", "BOSS_SMTP_PASSWORD")
                if os.environ.get(k)]
    suggestion = providers.suggest(str(cfg.get("user") or ""))
    return {
        "ok": True,
        "user": str(cfg.get("user") or ""),
        "sender_name": str(cfg.get("sender_name") or ""),
        "github": str(cfg.get("github") or ""),
        "host": str(cfg.get("host") or ""),
        "port": int(cfg.get("port") or 465),
        "use_tls": bool(cfg.get("use_tls", True)),
        "has_password": bool(str(cfg.get("password") or "").strip()),
        # env / secrets / file / none —— 界面据此提示「改这里不生效」
        "source": str(cfg.get("source") or "none"),
        "env_override": bool(env_keys),
        "env_keys": env_keys,
        "suggestion": suggestion,
        "demo_video": att.describe(str(cfg.get("demo_video") or "")),
        "showcase_image": att.describe(str(cfg.get("showcase_image") or "")),
        "limits": {"video_mb": att.VIDEO_MAX_BYTES // 1024 // 1024,
                   "image_mb": att.IMAGE_MAX_BYTES // 1024 // 1024},
        "secret_store_error": secrets_store.last_error(),
    }


@app.post("/api/email/test")
def api_email_test(body: EmailTestBody):
    """测连。没给授权码时用已保存的那个 —— 用户常常只想验证服务器对不对。"""
    from src.config import load_email_config
    from src.email.sender import check_connection

    saved = load_email_config()
    fields = {
        "user": body.user if body.user is not None else saved.get("user"),
        "password": body.password if body.password else saved.get("password"),
        "host": body.host if body.host is not None else saved.get("host"),
        "port": body.port if body.port is not None else saved.get("port"),
        "use_tls": body.use_tls if body.use_tls is not None else saved.get("use_tls"),
    }
    return check_connection(fields)


@app.post("/api/email/settings")
def api_email_save(body: EmailSettingsBody):
    """保存设置：授权码进加密存储，其余进 config.yaml。保存后按需测连。

    测不通也**照样保存** —— 用户填对了但当时网络抖一下，不该逼他重填授权码。
    """
    from src.config import load_email_config, save_email_settings
    from src.email import providers
    from src.utils import secrets_store

    file_fields: dict = {}
    for key in ("user", "sender_name", "github"):
        value = getattr(body, key)
        if value is not None:
            file_fields[key] = str(value).strip()

    # 服务器没填就按邮箱域名推导；认不出才留空让用户手填
    host = (body.host or "").strip()
    if not host and file_fields.get("user"):
        preset = providers.preset_for(file_fields["user"])
        if preset:
            host = preset.host
            file_fields["host"] = preset.host
            if body.port is None:
                file_fields["port"] = preset.port
            if body.use_tls is None:
                file_fields["use_tls"] = preset.use_tls
    elif host:
        file_fields["host"] = host

    if body.port is not None:
        file_fields["port"] = int(body.port)
    if body.use_tls is not None:
        file_fields["use_tls"] = bool(body.use_tls)

    warnings: list[str] = []
    if not file_fields.get("user"):
        warnings.append("发件邮箱为空，发信会被闸门拒绝")
    elif not providers.preset_for(file_fields["user"]) and not file_fields.get("host"):
        warnings.append("没认出这个邮箱服务商，请手动填写 SMTP 服务器")

    try:
        save_email_settings(file_fields)
    except Exception as exc:  # noqa: BLE001
        tracer.entry("app.py:api_email_save", "写 config.yaml 失败",
                     {"error": str(exc)}, scope="error")
        return {"ok": False, "error": f"保存失败：{exc}"}

    if body.password:
        data = secrets_store.load_secrets() or {}
        section = data.get("smtp")
        section = dict(section) if isinstance(section, dict) else {}
        section.update({
            "user": file_fields.get("user") or (load_email_config().get("user") or ""),
            "password": body.password,
        })
        if file_fields.get("host"):
            section["host"] = file_fields["host"]
        if "port" in file_fields:
            section["port"] = file_fields["port"]
        if "use_tls" in file_fields:
            section["use_tls"] = file_fields["use_tls"]
        data["smtp"] = section
        try:
            secrets_store.save_secrets(data)
        except Exception as exc:  # noqa: BLE001
            tracer.entry("app.py:api_email_save", "写加密存储失败",
                         {"error": str(exc)}, scope="error")
            return {"ok": False, "error": f"授权码保存失败：{exc}"}

    result: dict = {"ok": True, "warnings": warnings, "saved": sorted(file_fields)}
    if body.test:
        from src.email.sender import check_connection

        current = load_email_config()
        result["test"] = check_connection(current)
        if not result["test"].get("ok") and result["test"].get("reason") == "config_missing":
            warnings.append("还没有授权码，无法测试连接")
    return result


@app.post("/api/email/attachment/pick")
def api_email_attachment_pick(body: EmailAttachmentBody):
    """弹系统对话框选文件，校验后**复制**到附件目录。

    取消返回 ``{"cancelled": true}``：那是用户的选择，不是错误。
    """
    import sys

    from src.email import attachments as att
    from src.email import limits

    kind = str(body.kind or "").strip()
    if kind not in att.KINDS:
        return {"ok": False, "error": f"未知的附件槽位: {kind or '(空)'}"}
    if sys.platform != "win32":
        return {"ok": False, "error": "只有 Windows 支持系统文件对话框"}

    if kind == att.KIND_VIDEO:
        title = "选择演示视频"
        filt = ("视频|" + ";".join(f"*{e}" for e in limits.VIDEO_EXTS) + "|所有文件|*.*")
    else:
        title = "选择展示截图"
        filt = ("图片|" + ";".join(f"*{e}" for e in limits.IMAGE_EXTS) + "|所有文件|*.*")

    path = _pick_file(title, filt)
    if not path:
        return {"cancelled": True}

    try:
        stored = att.store(kind, path)
    except att.AttachmentError as exc:
        return {"ok": False, "error": str(exc)}

    from src.config import save_email_settings

    save_email_settings({att.CFG_KEYS[kind]: stored["path"]})
    return {"ok": True, **att.describe(stored["path"]), "kind": kind}


@app.post("/api/email/attachment/remove")
def api_email_attachment_remove(body: EmailAttachmentBody):
    """移除附件：删掉附件目录里的副本，并清空配置里的路径。"""
    from src.config import load_email_config, save_email_settings
    from src.email import attachments as att

    kind = str(body.kind or "").strip()
    if kind not in att.KINDS:
        return {"ok": False, "error": f"未知的附件槽位: {kind or '(空)'}"}

    cfg_key = att.CFG_KEYS[kind]
    current = str(load_email_config().get(cfg_key) or "")
    deleted = att.remove(current) if current else False
    save_email_settings({cfg_key: ""})
    return {"ok": True, "deleted": deleted, "kind": kind}


# ── 一键自动更新（ADR-0014）──────────────────────────────────────────────
#
# 检测是同步的（5 秒超时，失败也只是「这次没查到」）；下载 + 换包必须在
# 后台线程跑：几十 MB 的包 + robocopy 不指望一个 HTTP 请求撑住。前端点完
# 「立即更新」轮询 /api/update/status 看进度，等状态变成 restarting 就停。

UPDATE_REPO = (os.getenv("BOSS_UPDATE_REPO") or "a5yuan/yunsun").strip()
# 启动 updater 后给前端留出收到最后一条响应的窗口，再退出本进程。
_UPDATE_RESTART_DELAY = 2.0

_update_lock = threading.Lock()
_update_state: dict = {
    "running": False,
    "stage": "idle",   # idle / checking / downloading / applying / restarting / error
    "done": 0,
    "total": 0,
    "version": "",
    "error": "",
}


def _update_supported() -> tuple[bool, str]:
    """自动更新只在 Windows 的打包版里可用。

    源码模式没有可替换的 exe；开发机上点「立即更新」只会把整个仓库目录
    robocopy 掉，必须明确拒绝。
    """
    if sys.platform != "win32":
        return False, "自动更新只支持 Windows"
    if not app_paths.is_frozen():
        return False, "源码模式不支持自动更新，请使用打包版"
    return True, ""


@app.get("/api/update/check")
def api_update_check():
    """检查 GitHub Releases 最新版本。

    检查失败不抛 500：和 AI 探活一样返回 HTTP 200，用 ``ok`` / ``error``
    表达「没查成」，界面据此安静地不提示，而不是弹全局错误。
    """
    return check_latest(UPDATE_REPO, __version__)


@app.post("/api/update/apply")
def api_update_apply():
    """下载并准备换包；真正的重启由后台线程在起完 updater 后执行。"""
    ok, reason = _update_supported()
    if not ok:
        return {"ok": False, "error": reason}
    if session.running or any(
            state.get("running")
            for bucket in _ai_fills.values() for state in bucket.values()):
        return {"ok": False, "error": "任务运行中，先停止再更新"}

    with _update_lock:
        if _update_state["running"]:
            return {"ok": False, "error": "更新已在运行"}
        _update_state.update(running=True, stage="checking", done=0, total=0,
                             version="", error="")

    threading.Thread(target=_run_update, name="auto-update", daemon=True).start()
    return {"ok": True}


@app.get("/api/update/status")
def api_update_status():
    """更新进度快照。前端在下载期间轮询这个接口。"""
    return dict(_update_state)


def _run_update() -> None:
    """后台线程：复查版本 → 下载校验 → 生成 updater → 退出主进程。

    这里不信任前端传回来的 URL / 哈希：自己重新查一次 Release，避免把
    客户端输入直接当下载源。失败只改状态并留 tracer，不退出应用。
    """
    try:
        info = check_latest(UPDATE_REPO, __version__)
        if not info.get("has_update"):
            raise UpdateError(info.get("error") or "已经是最新版本")
        sha = info.get("sha256") or ""
        if not sha:
            raise UpdateError("发布缺少 SHA256，无法校验，已停止自动更新")
        version = info.get("latest_version") or "unknown"
        _update_state.update(stage="downloading", version=version)

        zip_path = os.path.join(tempfile.gettempdir(), f"yunsun-{version}.zip")

        def _progress(done: int, total: int) -> None:
            _update_state["done"] = int(done)
            _update_state["total"] = int(total)

        download(info["download_url"], zip_path, sha, progress=_progress)

        _update_state.update(stage="applying")
        updater = apply_update(zip_path, app_paths.exe_dir(), process_id=os.getpid())
        flags = (getattr(subprocess, "DETACHED_PROCESS", 0)
                 | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0))
        # 独立进程：父进程退出后它继续等 PID 消失再换文件。
        subprocess.Popen(["cmd", "/c", updater], close_fds=True, creationflags=flags)
        _update_state.update(running=False, stage="restarting")

        time.sleep(_UPDATE_RESTART_DELAY)
        os._exit(0)   # updater 正按 PID 等我们退出，不能被 atexit/清理流程拖住
    except Exception as exc:  # noqa: BLE001 - 后台线程边界，原因必须留给前端
        _update_state.update(running=False, stage="error", error=str(exc))
        tracer.entry("app.py:_run_update", "自动更新失败",
                     {"error": str(exc)}, scope="error")


# 生产模式：托管前端构建产物（webui/dist 复制到 server/static）
_STATIC_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "static")
if os.path.isdir(_STATIC_DIR):
    app.mount("/", StaticFiles(directory=_STATIC_DIR, html=True), name="static")
