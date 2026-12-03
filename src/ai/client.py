"""OpenAI 兼容 chat 客户端。

只依赖 requests，不引入 SDK：既能连本地代理（如 magpie），也能连 DeepSeek /
通义 / OpenAI 官方。凭据走三层优先级（环境变量 > 加密存储 > config.yaml），
统一由 src.config.load_ai_config 解析。

失败分成两类，因为处置完全不同：

- ``AuthError``（401 / 403）：密钥错了，重试只会拿到同样的 401 —— 立刻抛。
- ``RateLimitError``（429 / 5xx / 连接失败）：临时故障 —— 退避重试后仍失败才抛。

调用方（``server/session.py``）靠这个区分决定「中止筛选」还是「降级只采集」。
"""
import json
import threading
import time

import requests


_SEM: threading.BoundedSemaphore | None = None
_SEM_LOCK = threading.Lock()


def _llm_semaphore() -> threading.BoundedSemaphore:
    """模块级全局限流。

    容量取 ``ai.concurrency``。LLMClient.from_config() 有多个调用点，
    如果按实例限流会得到多个独立上限，所以这里只允许一个信号量。
    """
    global _SEM
    if _SEM is None:
        with _SEM_LOCK:
            if _SEM is None:
                from src.config import load_ai_config
                try:
                    capacity = int(load_ai_config().get("concurrency", 4))
                except Exception:
                    capacity = 4
                _SEM = threading.BoundedSemaphore(max(1, capacity))
    return _SEM


class LLMError(Exception):
    """模型调用失败（网络、鉴权、返回格式）。"""


class AuthError(LLMError):
    """密钥无效或无权访问（HTTP 401 / 403）。

    重试只会拿到同样的 401，所以一次都不重试：把用户引到设置页改密钥才有用。
    """


class RateLimitError(LLMError):
    """限流或服务暂时不可用（HTTP 429 / 5xx / 连接失败）。

    已经按 ``max_retries`` 退避重试过，仍失败才抛给调用方降级。
    """


# 429 是限流，5xx 是服务端临时故障，都值得退避重试；其余 4xx 是请求本身的问题。
def _is_retryable_status(code: int) -> bool:
    return code == 429 or code >= 500


def extract_json(text: str) -> dict:
    """从模型输出里抠出第一个完整 JSON 对象。

    模型偶尔会在 JSON 前后加解释或 ```json 围栏，这里不做正则替换，
    只按括号配对找最外层对象，失败抛 LLMError。
    """
    if not text:
        raise LLMError("模型返回为空")
    start = text.find("{")
    if start < 0:
        raise LLMError(f"返回里没有 JSON: {text[:120]}")
    depth, in_str, esc = 0, False, False
    for i in range(start, len(text)):
        ch = text[i]
        if in_str:
            if esc:
                esc = False
            elif ch == "\\":
                esc = True
            elif ch == '"':
                in_str = False
            continue
        if ch == '"':
            in_str = True
        elif ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                try:
                    return json.loads(text[start:i + 1])
                except json.JSONDecodeError as exc:
                    raise LLMError(f"JSON 解析失败: {exc}") from exc
    raise LLMError("JSON 不完整（括号未闭合）")


class LLMClient:
    def __init__(self, base_url: str, api_key: str = "", model: str = "",
                 timeout: float = 90.0, temperature: float = 0.3, max_retries: int = 2,
                 platform: str = "", kind: str = ""):
        if not base_url:
            raise LLMError("未配置 AI：请先在设置里填写 Base URL")
        if not model:
            raise LLMError("未配置 AI：请先在设置里选择模型")
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key or ""
        self.model = model
        self.timeout = timeout
        self.temperature = temperature
        self.max_retries = max_retries
        # 事件流用的上下文：platform 决定事件写到哪个平台的文件，
        # kind 区分这次调用是筛选还是生成招呼语。由调用方设置。
        self.platform = platform
        self.kind = kind

    @classmethod
    def from_config(cls) -> "LLMClient":
        from src.config import load_ai_config
        cfg = load_ai_config()
        return cls(base_url=cfg["base_url"], api_key=cfg["api_key"], model=cfg["model"],
                   timeout=cfg["timeout"], temperature=cfg["temperature"])

    def _headers(self) -> dict:
        h = {"Content-Type": "application/json"}
        if self.api_key:
            h["Authorization"] = f"Bearer {self.api_key}"
        return h

    def _post(self, payload: dict) -> str:
        """发一次 chat 请求，按状态码决定「立刻失败」还是「退避重试」。

        - 401 / 403 → ``AuthError``，不重试（重试还是 401）
        - 429 / 5xx / 连接失败 → 退避重试，最多 ``max_retries`` 次，仍失败抛 ``RateLimitError``
        - 其他 4xx（400 / 404…）→ ``LLMError``。400 大概率是模型名写错，
          所以消息里带上模型名和 base_url，不然用户只能猜。
        """
        last = ""
        for attempt in range(self.max_retries + 1):
            started = time.perf_counter()
            try:
                with _llm_semaphore():
                    resp = requests.post(self.base_url + "/chat/completions",
                                         headers=self._headers(), json=payload,
                                         timeout=self.timeout)
            except requests.RequestException as exc:
                # 连不上和 429/5xx 一样属于临时故障，走同一条重试路径
                last = f"{type(exc).__name__}: {exc}"
                self._record_call(None, time.perf_counter() - started, False)
                if attempt < self.max_retries:
                    time.sleep(1.5 * (attempt + 1))
                continue

            code = resp.status_code
            if code in (401, 403):
                self._record_call(None, time.perf_counter() - started, False)
                raise AuthError(
                    f"HTTP {code}: 密钥无效或无权访问"
                    f"（model={self.model} base_url={self.base_url}）")
            if _is_retryable_status(code):
                last = f"HTTP {code}: {(resp.text or '')[:200]}"
                self._record_call(None, time.perf_counter() - started, False)
                if attempt < self.max_retries:
                    time.sleep(1.5 * (attempt + 1))
                continue
            if code >= 400:
                self._record_call(None, time.perf_counter() - started, False)
                raise LLMError(f"HTTP {code}: {(resp.text or '')[:200]}"
                               f"（model={self.model} base_url={self.base_url}）")

            data = resp.json()
            self._record_call(data, time.perf_counter() - started, True)
            return ((data.get("choices") or [{}])[0].get("message") or {}).get("content") or ""
        raise RateLimitError(f"模型服务暂时不可用（已重试 {self.max_retries} 次）: {last}")

    def _record_call(self, data, elapsed: float, ok: bool) -> None:
        """写一条 ai_call 事件。

        token 数从响应里的 usage 取，取不到就留空——不编。
        写事件失败不影响模型调用本身。
        """
        usage = (data or {}).get("usage") or {} if isinstance(data, dict) else {}
        tokens_in = usage.get("prompt_tokens")
        tokens_out = usage.get("completion_tokens")
        try:
            from src.storage import events
            events.record("ai_call", self.platform or "", kind=self.kind or "",
                          model=self.model, tokens_in=tokens_in, tokens_out=tokens_out,
                          duration_ms=int(elapsed * 1000), ok=ok)
        except Exception:  # noqa: BLE001
            pass

    def chat(self, messages: list, max_tokens: int = 1200,
             temperature: float | None = None, json_mode: bool = False) -> str:
        payload = {
            "model": self.model,
            "messages": messages,
            "max_tokens": max_tokens,
            "temperature": self.temperature if temperature is None else temperature,
        }
        if json_mode:
            try:
                return self._post({**payload, "response_format": {"type": "json_object"}})
            except (AuthError, RateLimitError):
                # 这两类跟请求体无关，再发一次只会重复同样失败：鉴权错还多烧一次请求
                raise
            except LLMError as exc:
                # 部分代理不支持 response_format，退回纯提示词约束
                if "HTTP 4" not in str(exc):
                    raise
        return self._post(payload)

    def chat_json(self, messages: list, max_tokens: int = 1200) -> dict:
        return extract_json(self.chat(messages, max_tokens=max_tokens, json_mode=True))
