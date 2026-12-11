"""小红书适配器：采集半边（搜索 / 列表 / 原生点击 / 读正文）。

小红书没有岗位卡片，招聘信息散落在**笔记**里，联系方式通常是正文里的邮箱，
也没有薪资和公司在线状态。投递走独立邮件模块（ADR-0009），所以这里所有
投递方法统一返回 ``unsupported``。

关键页面事实（见 ``docs/research/xhs-recon-2026-12-08.md``）：
- 搜索页卡片是 ``section.note-item``，卡片里 ``a[href="/explore/<id>"]``
  虽然 ``display:none``，但 href 还在，note id 从这里取。
- 直接导航 ``/explore/<id>`` 会 404（缺 ``xsec_token``），只能对卡片坐标
  发原生鼠标事件，让 SPA 自己补 token。
- 正文节点是 ``#detail-desc``；出现「当前笔记暂时无法浏览 / 打开小红书App」
  说明网页端看不了，归类为 skip，不是解析失败。
"""
import json
import re
import time
from urllib.parse import parse_qs, quote, urlparse

from src.adapters.base import (
    ClickResult,
    JobCard,
    ListResult,
    LoginProbe,
    OnlineProbe,
    Page,
    Ready,
    SearchCriteria,
    Tab,
)
from src.core.browser import StopError
from src.core.js_loader import load_js
from src.focus_lock import foreground
from src.xhs.extract import extract_note
from src.xhs.recruit import classify

HOME_URL = "https://www.xiaohongshu.com/explore"
# 2026-12 复测：旧的 /website-login 已被小红书 302 到 oia.xiaohongshu.com/oia
# ——「下载 App / 直接在 App 内打开」拦截页，**没有二维码**，用户会卡在那。
# 现在真正的扫码入口就是首页 /explore：未登录时它会自己弹出微信/手机号扫码浮层。
# 所以登录页直接指首页，不再用已废弃的 website-login。
LOGIN_URL = "https://www.xiaohongshu.com/explore"
SEARCH_BASE = "https://www.xiaohongshu.com/search_result"

# 笔记没有薪资字段。空字符串会触发采集器的登录熔断（collector.py 的
# 「薪资为空 / ****」分支），所以用「面议」表示未标注，不编造区间。
NOTE_SALARY = "面议"

_NOTE_ID_RE = re.compile(r"/explore/([^/?#]+)")
_UNSUPPORTED = "unsupported: delivery_mode_email"


def _dt(fn: str, msg: str, data: dict | None = None):
    """写入 tracer（延迟导入避免循环依赖；缺失时静默）。"""
    try:
        from server.tracer import tracer
        tracer.internal(f"xhs.py:{fn}", msg, data or {}, scope="xhs")
    except Exception:
        pass


def _json_value(raw, default):
    """页面脚本统一返回 JSON 字符串；兼容门面已经解析过的情况。"""
    if isinstance(raw, str):
        try:
            return json.loads(raw or "null")
        except json.JSONDecodeError:
            return default
    return raw if raw is not None else default


def _unsupported() -> dict:
    return {"ok": False, "reason": _UNSUPPORTED}


class XhsAdapter:
    site = "xhs"
    display_name = "小红书"
    # 投递由独立邮件模块负责（ADR-0009），适配器不实现任何投递动作。
    delivery_mode = "unsupported"

    # 小红书只认关键词：城市 / 薪资 / 工作性质 / 学历在笔记正文里没有结构化字段，
    # 前端不该给用户展示这些框，否则填了也不生效，是骗人的。
    supports_city = False
    supports_salary = False
    supports_job_nature = False
    supports_degree = False
    supports_experience = False
    # 关键词搜索是唯一路线：关掉会清空 query 停在首页干等 2 分钟
    requires_keyword_search = True

    # 推荐检索词（ADR-0012）：小红书的检索词决定了来的是招聘方还是求职者。
    # 「Agent开发」搜出来的 28 条里只有 1 条真招聘，其余全是入职日记和面经；
    # 「Agent 招聘」30 条里 28 条是真招聘。这组词是实测有效的，直接给用户点。
    suggested_queries = (
        "Agent 招聘", "AI 岗位招聘", "Agent 内推",
        "AI 应用开发 招聘", "大模型 招聘",
    )

    def __init__(self, page: Page | None = None, click_timing: dict | None = None):
        self.page = page
        self._click_timing = dict(click_timing or {})
        settle = self._click_timing.get("click_settle_s", 0.6)
        self._click_settle = float(settle) if settle is not None else 0.6
        # 实测详情浮层约 2s 才把 note id 写进 URL；1s 会把成功点击误判成失败。
        land = self._click_timing.get("click_land_timeout_s", 2.5)
        self._click_land_timeout = float(land) if land is not None else 2.5
        # 同一实例内缓存卡片标题 / 作者；read_detail 时页面已经换成详情浮层，
        # 列表 DOM 可能不在，靠这里补 title / company。
        # 从小红书详情浮层回到列表时用得上：详情是同一标签页内的路由切换，
        # 读完正文如果不回来，后续 click_card 找不到任何卡片（实测卡死）。
        self._list_url = ""
        self._titles: dict[str, str] = {}
        self._authors: dict[str, str] = {}

    def owns_url(self, url: str) -> bool:
        return "xiaohongshu.com" in (url or "")

    def pick_target(self, targets: list[Tab]) -> Tab | None:
        """从 xiaohongshu 标签页里挑最像在用的那个。

        搜索页 > 笔记页 > 其他；登录入口降权，避免接到刚打开的风控页。
        """
        targets = [p for p in (targets or []) if self.owns_url(p.get("url", ""))]
        if not targets:
            return None

        def score(p):
            url = (p.get("url") or "").lower()
            s = 0
            if p.get("type") == "page":
                s += 10
            if "/search_result" in url:
                s += 5
            if "/explore" in url:
                s += 2
            if "login" in url:
                s -= 8
            return s

        return sorted(targets, key=score, reverse=True)[0]

    def home_url(self) -> str:
        return HOME_URL

    def login_url(self) -> str:
        return LOGIN_URL

    def reload(self) -> dict:
        if self.page is None:
            return {"ok": False, "reason": "no_page"}
        try:
            self.page.evaluate("location.reload()")
            return {"ok": True, "reason": ""}
        except StopError:
            raise
        except Exception as exc:
            return {"ok": False, "reason": f"{type(exc).__name__}: {exc}"}

    def _scroll(self, mode: str) -> dict:
        if self.page is None:
            return {"ok": False, "reason": "no_page"}
        try:
            js = load_js("xhs_scroll.js", {"__XHS_SCROLL_MODE__": mode})
            raw = _json_value(self.page.get_value(self.page.evaluate(js)), {})
            return raw if isinstance(raw, dict) else {}
        except StopError:
            raise
        except Exception as exc:
            return {"ok": False, "reason": f"{type(exc).__name__}: {exc}"}

    def scroll_list(self) -> dict:
        return self._scroll("list")

    def scroll_detail(self) -> dict:
        return self._scroll("detail")

    def scroll_position(self) -> dict:
        raw = self._scroll("position")
        try:
            return {"scrollTop": int(raw.get("scrollTop") or 0)}
        except (TypeError, ValueError):
            return {"scrollTop": 0}

    def probe_login(self) -> LoginProbe:
        if self.page is None:
            return {"state": "unknown", "source": "no_page"}
        try:
            info = _json_value(self.page.get_value(self.page.evaluate(load_js("xhs_login.js"))), {})
            if isinstance(info, dict):
                return {
                    "state": info.get("state") or "unknown",
                    "source": info.get("source") or "?",
                }
        except StopError:
            raise
        except Exception as exc:  # noqa: BLE001
            _dt("probe_login", "exception", {"exc_type": type(exc).__name__, "exc": str(exc)})
        return {"state": "unknown", "source": "exception"}

    def search_url(self, c: SearchCriteria) -> str:
        """小红书搜索页只认关键词与 type=51（笔记类型）。"""
        query = c.get("query") or ""
        return f"{SEARCH_BASE}?keyword={quote(query)}&type=51"

    def matches_criteria(self, url: str, c: SearchCriteria) -> bool:
        """只比较搜索页的 keyword；城市 / 薪资 / 工作性质 / 学历 / 经验在笔记里没有对应字段。"""
        parsed = urlparse(url or "")
        if "xiaohongshu.com" not in (parsed.netloc or ""):
            return False
        if "/search_result" not in (parsed.path or ""):
            return False
        qs = parse_qs(parsed.query)
        return qs.get("keyword", [""])[0] == (c.get("query") or "")

    def wait_results(self, timeout: float = 14.0) -> Ready:
        deadline = time.time() + timeout
        while time.time() < deadline:
            time.sleep(0.5)
            jobs = self.list_jobs().get("jobs") or []
            if jobs:
                return {"ok": True, "state": "ready", "reason": ""}
        login = self.probe_login()
        state = "timeout" if login.get("state") == "in" else "login"
        return {"ok": False, "state": state, "reason": "results_not_loaded"}

    def list_jobs(self) -> ListResult:
        if self.page is None:
            return {"ok": False, "jobs": [], "reason": "no_page"}
        try:
            raw = _json_value(self.page.get_value(self.page.evaluate(load_js("xhs_list.js"))), {})
            if not isinstance(raw, dict):
                raise TypeError(f"unexpected list type: {type(raw).__name__}")
            if raw.get("ok") is False:
                # 探针自己捕获了页面异常。不能当成「没有卡片」交给引擎去滚动，
                # 否则页面结构变化会表现为「列表加载慢」，没人知道探针挂了。
                reason = str(raw.get("reason") or "list_probe_failed")
                _dt("list_jobs", "probe_failed", {"reason": reason})
                return {"ok": False, "jobs": [], "reason": f"list_probe_failed:{reason}"}
            items = raw.get("items")
            if not isinstance(items, list):
                raise TypeError(f"unexpected items type: {type(items).__name__}")
            jobs: list[JobCard] = []
            for item in items:
                if not isinstance(item, dict):
                    continue
                card = self._to_card(item)
                if card is None:
                    continue
                note_id = card["job_id"]
                self._titles[note_id] = card["title"]
                self._authors[note_id] = card["company"]
                jobs.append(card)
            return {"ok": True, "jobs": jobs, "reason": ""}
        except StopError:
            raise
        except Exception as exc:
            _dt("list_jobs", "exception", {"exc_type": type(exc).__name__, "exc": str(exc)})
            return {"ok": False, "jobs": [], "reason": f"evaluate_failed:{type(exc).__name__}"}

    @staticmethod
    def _note_id(href: str) -> str:
        match = _NOTE_ID_RE.search(href or "")
        return match.group(1) if match else ""

    def _to_card(self, item: dict) -> JobCard | None:
        href = str(item.get("href") or "")
        note_id = self._note_id(href)
        if not note_id:
            return None
        author = str(item.get("author") or "").strip()
        return {
            "job_id": note_id,
            "title": str(item.get("title") or "").strip(),
            "salary": NOTE_SALARY,
            "area": "",
            # 小红书没有公司字段，先用作者昵称占位。
            "company": author,
            "raw": {
                "href": href,
                "text": str(item.get("text") or ""),
                "index": item.get("index"),
            },
        }

    def probe_online(self, job_id: str) -> OnlineProbe:
        """笔记没有「在线状态」这个概念。"""
        return {"ok": False, "reason": "unsupported: note_has_no_online_state"}

    def click_card(self, job_id: str) -> ClickResult:
        """对封面派发合成鼠标事件；URL 没变化时才用坐标兜底点一次。

        合成事件是主路径：这个瀑布流由 JS 计算布局，22 张卡片的
        getBoundingClientRect 和 CDP DOM.getBoxModel 都返回同一个坐标，
        坐标点击不可信。原生 Input.dispatchMouseEvent 只在合成事件失败后
        试一次，作为结构变化时的兜底。
        """
        if self.page is None:
            return {"ok": False, "index": -1, "total": 0, "reason": "no_page"}
        note_id = str(job_id or "")
        try:
            info = self._dispatch_click(note_id)
            index = info.get("index", -1)
            index = index if isinstance(index, int) else -1
            total = info.get("total", 0)
            total = total if isinstance(total, int) else 0
            if not info.get("ok") and total == 0:
                # 可能还停在上一篇的详情浮层里：先回列表，再试一次
                if self._restore_list():
                    info = self._dispatch_click(note_id)
                    index = info.get("index", -1)
                    index = index if isinstance(index, int) else -1
                    total = info.get("total", 0)
                    total = total if isinstance(total, int) else 0

            if not info.get("ok"):
                reason = str(info.get("reason") or "not_found")
                _dt("click_card", "dispatch_failed",
                    {"note_id": note_id[:32], "total": total, "reason": reason})
                return {"ok": False, "index": -1, "total": total, "reason": reason}

            _dt("click_card", "synthetic_dispatched",
                {"note_id": note_id[:32], "index": index,
                 "cover": str(info.get("cover") or "")})
            if self._wait_click_landed(note_id):
                return {"ok": True, "index": index, "total": total, "reason": ""}

            # 合成事件没让 URL 变化，才用（不可信的）封面中心做一次原生兜底。
            try:
                x, y = int(info.get("x")), int(info.get("y"))
            except (TypeError, ValueError):
                x = y = None
            if x is None or y is None or x <= 0 or y <= 0:
                return {"ok": False, "index": index, "total": total,
                        "reason": "click_not_effective"}
            _dt("click_card", "native_fallback",
                {"note_id": note_id[:32], "x": x, "y": y})
            self._native_click(x, y)
            if self._wait_click_landed(note_id):
                return {"ok": True, "index": index, "total": total, "reason": ""}
            return {"ok": False, "index": index, "total": total,
                    "reason": "click_not_effective"}
        except StopError:
            raise
        except Exception as exc:
            _dt("click_card", "exception", {"exc_type": type(exc).__name__, "exc": str(exc)})
            return {"ok": False, "index": -1, "total": 0,
                    "reason": f"evaluate_failed:{type(exc).__name__}"}

    def _dispatch_click(self, note_id: str) -> dict:
        js = load_js("xhs_click.js", {"__NOTE_ID__": json.dumps(note_id, ensure_ascii=False)})
        info = _json_value(self.page.get_value(self.page.evaluate(js)), {})
        return info if isinstance(info, dict) else {}

    def _native_click(self, x: int, y: int) -> None:
        """切前台 + 设备级鼠标事件；坐标点击会抢窗口焦点，必须持锁串行。"""
        with foreground():
            self.page.bring_to_front()
            self.page.native_click(x, y)
            if self._click_settle:
                time.sleep(self._click_settle)

    def _wait_click_landed(self, note_id: str, timeout: float | None = None) -> bool:
        """等 URL 里出现 note id（详情浮层打开后 SPA 才改 URL），不是等 DOM。"""
        timeout = self._click_land_timeout if timeout is None else timeout
        deadline = time.time() + timeout
        while True:
            try:
                url = self.page.get_value(self.page.evaluate("location.href")) or ""
            except StopError:
                raise
            except Exception:
                url = ""
            if note_id and f"/explore/{note_id}" in str(url):
                return True
            if time.time() >= deadline:
                return False
            time.sleep(0.1)

    def _page_url(self) -> str:
        try:
            return str(self.page.get_value(self.page.evaluate("location.href")) or "")
        except StopError:
            raise
        except Exception:
            return ""

    def _card_count(self) -> int:
        try:
            raw = self.page.get_value(
                self.page.evaluate("document.querySelectorAll('section.note-item').length"))
            return int(raw or 0)
        except StopError:
            raise
        except Exception:
            return 0

    def _restore_list(self, timeout: float = 8.0) -> bool:
        """从笔记详情回到搜索结果页，返回是否已在列表上。

        小红书的笔记是**同一标签页内的浮层路由**：点开卡片后 URL 变成
        ``/explore/<id>``，列表卡片全部从 DOM 消失。读完不回来的话，
        后续 click_card 一张卡都找不到，采集会停在那里干等（实测 10/20 卡死）。
        """
        if self.page is None:
            return False
        url = self._page_url()
        if "search_result" in url and self._card_count() > 0:
            self._list_url = url
            return True

        # 先试 history.back()：SPA 内部返回，比整页重载快得多
        try:
            self.page.evaluate("history.back()")
        except StopError:
            raise
        except Exception:
            pass

        deadline = time.time() + timeout
        while time.time() < deadline:
            url = self._page_url()
            if "search_result" in url and self._card_count() > 0:
                self._list_url = url
                _dt("restore_list", "back_ok", {"url": url[:80]})
                return True
            time.sleep(0.2)

        # 兜底：直接重新导航到记住的列表地址
        if self._list_url:
            try:
                self.page.send_cdp("Page.navigate", {"url": self._list_url})
            except StopError:
                raise
            except Exception:
                pass
            deadline = time.time() + timeout
            while time.time() < deadline:
                if "search_result" in self._page_url() and self._card_count() > 0:
                    _dt("restore_list", "navigate_ok", {"url": self._list_url[:80]})
                    return True
                time.sleep(0.2)

        _dt("restore_list", "failed", {"url": self._page_url()[:80]})
        return False

    def read_detail(self, job_id: str, max_wait: float = 3.0) -> dict:
        """轮询 ``#detail-desc`` 读正文；App 墙返回可识别的 skip，不抛异常。"""
        if self.page is None:
            return {"error": "no_page", "message": "没有可用的页面"}
        note_id = str(job_id or "")
        step = 0.25
        elapsed = 0.0
        try:
            while elapsed < max_wait:
                info = _json_value(
                    self.page.get_value(self.page.evaluate(load_js("xhs_detail.js"))), {})
                if not isinstance(info, dict):
                    info = {}
                if info.get("app_wall"):
                    _dt("read_detail", "app_wall", {"note_id": note_id[:32]})
                    return {
                        "success": False,
                        "skipped": True,
                        "skip_reason": "app_wall",
                        "reason": "app_wall",
                        "error": "app_wall",
                        "message": "当前笔记需要 App 查看，已跳过",
                    }
                body = str(info.get("text") or "")
                if body:
                    payload = self._detail_payload(note_id, body, info)
                    # 读完立刻回列表：详情是同一标签页的浮层路由，不回就采集不下去
                    payload["list_restored"] = self._restore_list()
                    return payload
                time.sleep(step)
                elapsed += step
            return {"error": "timeout", "message": f"笔记正文未加载 ({max_wait}s)"}
        except StopError:
            raise
        except Exception as exc:
            _dt("read_detail", "exception", {"exc_type": type(exc).__name__, "exc": str(exc)})
            return {"error": type(exc).__name__, "message": str(exc)}

    def screen_detail(self, detail: dict) -> dict:
        """采集闸门：判定这条笔记是不是招聘帖（ADR-0012）。

        采集器在 ``save_job`` 之前调用；返回 ``is_recruiting=False`` 的会被
        写进 ``rejected_*.json`` 而不是主文件。

        只有小红书需要这一步 —— BOSS / 智联的列表本身就是岗位卡片，
        不存在「求职者叙事混进岗位流」的问题。基类不声明这个方法，
        采集器用 ``hasattr`` 探测。
        """
        return classify(detail.get("jd", ""), detail.get("title", ""))

    def _detail_payload(self, note_id: str, body: str, info: dict) -> dict:
        title = self._titles.get(note_id) or str(info.get("title") or "") or f"笔记 {note_id}"
        author = self._authors.get(note_id) or ""
        extracted = extract_note(body, title)
        return {
            "success": True,
            "source": "xhs-note",
            "security_id": note_id,
            # note id 在页面内稳定，兼作持久化主键与复核页定位键。
            "encrypt_job_id": note_id,
            "title": title,
            "salary": NOTE_SALARY,
            "location": extracted["base"],
            "area": "",
            "experience": "",
            "degree": "",
            "jd": body,
            "address": "",
            "boss_name": author,
            "boss_title": "",
            "boss_active": "",
            "skills": [],
            "welfare": [],
            "job_labels": [],
            # 公司名宁可空着也别拿作者顶（ADR-0009）：作者昵称当公司会让模型误判，
            # 作者信息单独放 author，提示词那边知道怎么用。
            "company": extracted["company"],
            "author": author,
            "company_stage": "",
            "company_scale": "",
            "industry": "",
            "company_intro": "",
            "company_labels": [],
            "note_url": str(info.get("url") or ""),
            "platform": self.site,
            "base": extracted["base"],
            "is_agency": extracted["is_agency"],
            "agency_hits": extracted["agency_hits"],
            "contacts": {
                "email": extracted["email"],
                "emails": extracted["emails"],
            },
        }

    def open_chat(self, job_id: str) -> dict:
        return _unsupported()

    def open_conversation(self, hints: list[str] | None = None, timeout: float = 12.0) -> dict:
        return _unsupported()

    def chat_input_ready(self) -> dict:
        return _unsupported()

    def chat_url(self) -> dict:
        return _unsupported()

    def fill_greeting(self, text: str, attempts: int = 4) -> dict:
        return _unsupported()

    def apply_state(self, job_id: str) -> dict:
        return _unsupported()

    def apply(self, job_id: str) -> dict:
        return _unsupported()

    def send_message(self, text: str) -> dict:
        return _unsupported()


from src.adapters.registry import register_adapter  # noqa: E402

register_adapter("xhs", XhsAdapter)
