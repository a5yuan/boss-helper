"""筛选提示词：默认值留在代码里，用户覆盖放在 ``prompts/*.md``。

默认值必须在代码里有一份（ADR-0007）：``prompts/`` 被删、被改坏、被
gitignore 之后程序仍要能跑。文件只做覆盖，不做唯一来源，所以
``screen.py`` 不再保留常量副本，只调 :func:`load_prompts`。

``load_prompts`` 带 mtime 缓存，文件没变就不重读——它在每个岗位的
``analyze_job`` 里都会被调用，每次重读文件太慢。
"""
import hashlib
import os
import string
import sys
import threading

# 打包（PyInstaller）后 prompts/ 跟着可执行文件走，源码模式在项目根。
# 规则与 src/config.py 的 CONFIG_PATH 保持一致，别让两处算出不同目录。
if getattr(sys, "frozen", False):
    PROMPTS_DIR = os.path.join(os.path.dirname(os.path.abspath(sys.executable)), "prompts")
else:
    _PROJECT_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    PROMPTS_DIR = os.path.join(_PROJECT_DIR, "prompts")

SYSTEM_FILE = "screen_system.md"
USER_FILE = "screen_user.md"

# user 模板 .format() 需要的键（13 个岗位字段 + resume）。
# 多一个都会在运行期抛 KeyError，所以保存前对着这张表校验。
TEMPLATE_FIELDS = (
    "resume",
    "title", "company", "stage", "scale", "industry", "salary",
    "experience", "degree", "location", "skills", "welfare", "intro", "jd",
)

# 模板里必须出现的输出字段名：缺了模型会给自由文本，JSON 解析必然失败
OUTPUT_FIELDS = ("score", "verdict", "greeting")

DEFAULT_SYSTEM = """你是一名资深技术招聘顾问，同时替求职者做岗位初筛。

你的判断标准：
1. 硬性条件（技能栈、经验年限、学历、行业）优先，硬伤直接 skip。
2. 技术方向要对口：做过相似系统比堆关键词更重要。
3. 打招呼要说人话：具体、克制、有信息量，不要模板腔。

你只输出 JSON，不输出任何解释、前后缀或 markdown 围栏。"""

DEFAULT_USER = """## 求职者简历
{resume}

## 岗位
- 标题：{title}
- 公司：{company}（{stage}{scale}{industry}）
- 薪资：{salary}
- 经验 / 学历：{experience} / {degree}
- 地点：{location}
- 技能标签：{skills}
- 福利：{welfare}
- 公司介绍：{intro}
- 岗位描述：
{jd}

## 输出要求
严格输出这个 JSON 结构：
{{"score": 0, "verdict": "apply", "reasons": [], "gaps": [], "greeting": ""}}

- score：0-100 的匹配度整数
- verdict：apply（值得投）/ maybe（可以聊）/ skip（不投）
  * 硬性排除：JD 明确要求线下 / 现场面试或到岗面谈，或岗位本身就是实习（标题或岗位类型写明实习生 / 实习岗 / 暑期实习 / 日常实习）时，一律 skip，reasons 第一条写清命中点
  * 以下不算排除，不得因此 skip：线上面试 / 视频面试 / 远程面试 / 可线下面试；实习证明 / 实习期薪资 / 实习经历；带实习生 / 实习生导师 / 非实习 / 社招
- reasons：2-3 条，每条一句，必须引用 JD 里的具体要求，说明为什么匹配
- gaps：1-2 条主要不匹配点，没有就给空数组
- greeting：给 BOSS 直聘的第一条招呼语，80-120 字，严格不超过 140 字。要求：
  * 用「角色 + 技术栈」说明身份，例如「做 Agent 与 RAG 工程」，不写姓名
  * 严禁出现真实姓名（含「X先生」「X女士」这类姓氏称呼）、手机号、邮箱、微信号、住址等任何联系方式
  * 严禁使用「我是XXX」「我叫XXX」「您好，我是…」这类自我介绍句式
  * 说清我做过什么可对应的事、想聊什么
  * 至少提到 JD 里的 1 个具体要求，并给出简历里能对应的事实
  * 不堆形容词、不喊口号、不复述岗位标题
  * 直接进入技术内容，不要客套，结尾不要反问问句堆叠
- 简历中的真实姓名、手机号、邮箱、微信号、住址只用于你判断匹配度，禁止出现在 greeting 里。"""

__all__ = [
    "DEFAULT_SYSTEM",
    "DEFAULT_USER",
    "OUTPUT_FIELDS",
    "PROMPTS_DIR",
    "SYSTEM_FILE",
    "TEMPLATE_FIELDS",
    "USER_FILE",
    "is_custom",
    "load_prompts",
    "prompt_fingerprint",
    "reset_prompts",
    "save_prompts",
    "snapshot",
    "template_fields",
    "validate_user_template",
]

_lock = threading.Lock()

# name -> ((mtime_ns, size), 文本)。文件被删时整条清掉。
_cache: dict[str, tuple[tuple[int, int], str]] = {}


def _path(name: str) -> str:
    return os.path.join(PROMPTS_DIR, name)


def _forget(name: str) -> None:
    with _lock:
        _cache.pop(name, None)


def _read_override(name: str) -> str:
    """读覆盖文件；不存在 / 空文件 / 读不动都返回 ""（调用方回落到默认值）。"""
    path = _path(name)
    try:
        st = os.stat(path)
    except OSError:
        _forget(name)
        return ""
    sig = (st.st_mtime_ns, st.st_size)
    with _lock:
        hit = _cache.get(name)
        if hit and hit[0] == sig:
            return hit[1]
    try:
        with open(path, "r", encoding="utf-8") as f:
            text = f.read().strip()
    except (OSError, UnicodeDecodeError):
        return ""
    with _lock:
        _cache[name] = (sig, text)
    return text


def load_prompts() -> tuple[str, str]:
    """当前生效的 ``(system, user)``：有覆盖用覆盖，没有用默认值。"""
    system = _read_override(SYSTEM_FILE) or DEFAULT_SYSTEM
    user = _read_override(USER_FILE) or DEFAULT_USER
    return system, user


def is_custom(part: str) -> bool:
    """这一半是不是被用户覆盖过（= prompts/ 下有非空文件）。"""
    if part not in ("system", "user"):
        raise ValueError(f"part 只能是 system 或 user，收到 {part!r}")
    return bool(_read_override(SYSTEM_FILE if part == "system" else USER_FILE))


def prompt_fingerprint() -> str:
    """生效提示词的指纹，进计划缓存键。

    两半一起哈希：用户常改的是 user 模板里的判定规则，只哈希 system 等于
    缓存永远不失效（AI 内容配置子系统「已知陷阱」）。
    """
    system, user = load_prompts()
    return hashlib.sha256((system + "\x00" + user).encode("utf-8")).hexdigest()[:12]


def template_fields(text: str) -> list[str]:
    """模板里真实出现的占位符名（按出现顺序，可重复）。

    必须走 ``string.Formatter().parse()``：模板里本来就有 ``{{"score": 0}}``
    这种转义写法，用正则数花括号会把 JSON 示例里的键当成占位符。
    花括号不成对时抛 ``ValueError``，由调用方翻译成人话。
    """
    names: list[str] = []
    for _literal, field_name, _spec, _conv in string.Formatter().parse(text):
        if field_name is None:
            continue
        # 支持 {a.b} / {a[0]}：只看根名字，那才是 .format() 需要的键
        names.append(field_name.split(".")[0].split("[")[0].strip())
    return names


def validate_user_template(text: str) -> list[str]:
    """返回错误列表，空列表表示可以保存。

    三条规则：必须有 ``{resume}``；字段名必须在允许集合内；必须仍然描述
    JSON 输出（``score`` / ``verdict`` / ``greeting``）。
    """
    body = (text or "").strip()
    if not body:
        return ["用户模板是空的：至少要有 {resume} 和输出要求"]
    try:
        fields = template_fields(body)
    except ValueError as exc:
        return ["花括号不成对（" + str(exc) + "）：模板里的 JSON 示例要写成双层花括号，"
                "例如 " + '{{"score": 0}}']

    errors: list[str] = []
    seen: set[str] = set()
    for name in fields:
        if not name:
            errors.append("出现了空占位符 {}，请写成 {resume} 这样的具名占位符")
            continue
        if name in seen:
            continue
        seen.add(name)
        if name not in TEMPLATE_FIELDS:
            errors.append(f"出现了未知字段 {{{name}}}，会导致填充时 KeyError")
    if "resume" not in seen:
        errors.append("缺少占位符 {resume}，模型看不到简历正文")
    for name in OUTPUT_FIELDS:
        if name not in body:
            errors.append(f"模板里找不到输出字段 {name}，模型会返回自由文本")
    return errors


def save_prompts(system: str | None = None, user: str | None = None) -> dict:
    """校验后写入 ``prompts/``，返回 ``{ok, errors, written}``。

    传 ``None`` 的那一半不动；要恢复默认请用 :func:`reset_prompts`
    （写空文件等于「悄悄回到默认」，看不出发生过什么，不如删掉）。
    """
    errors: list[str] = []
    if system is not None and not system.strip():
        errors.append("系统提示词不能为空；想恢复默认请用「恢复默认」")
    if user is not None:
        errors.extend(validate_user_template(user))
    if errors:
        return {"ok": False, "errors": errors, "written": []}

    written: list[str] = []
    os.makedirs(PROMPTS_DIR, exist_ok=True)
    for name, text in ((SYSTEM_FILE, system), (USER_FILE, user)):
        if text is None:
            continue
        with open(_path(name), "w", encoding="utf-8", newline="") as f:
            f.write(text.strip() + "\n")
        _forget(name)
        written.append(name)
    return {"ok": True, "errors": [], "written": written}


def reset_prompts(part: str = "all") -> dict:
    """删掉覆盖文件回到默认值，返回 ``{ok, errors, removed}``。

    文件本来就不存在也算成功——「回到默认」的结果是一样的。
    """
    if part not in ("system", "user", "all"):
        return {"ok": False, "errors": [f"part 只能是 system / user / all，收到 {part!r}"],
                "removed": []}
    pairs = [(SYSTEM_FILE, "system"), (USER_FILE, "user")]
    if part != "all":
        pairs = [p for p in pairs if p[1] == part]
    removed: list[str] = []
    for name, label in pairs:
        try:
            os.remove(_path(name))
            removed.append(label)
        except FileNotFoundError:
            pass
        except OSError as exc:
            return {"ok": False, "errors": [f"删除 {name} 失败：{exc}"], "removed": removed}
        _forget(name)
    return {"ok": True, "errors": [], "removed": removed}


def snapshot() -> dict:
    """给接口用的当前状态：生效文本 + 是否是覆盖 + 默认值 + 占位符。"""
    system, user = load_prompts()
    return {
        "system": system,
        "user": user,
        "is_custom_system": is_custom("system"),
        "is_custom_user": is_custom("user"),
        "defaults": {"system": DEFAULT_SYSTEM, "user": DEFAULT_USER},
        "placeholders": template_fields(user),
        "fingerprint": prompt_fingerprint(),
    }
