"""小红书笔记正文抽取：邮箱 / Base / 薪资 / 公司 / 中介信号。

纯函数模块，只依赖标准库，不做任何 I/O。小红书笔记是自由文本，这里只
抽取明确出现的信息，宁缺勿编——公司尤其不能从标题或作者推断。
"""
import re

_EMAIL_RE = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}")

# Base 行：可带定位 emoji，标签必须出现在行首且后面跟冒号。
_BASE_RE = re.compile(
    r"^[ \t]*(?:📍\s*)?(?:base|工作地点|坐标|地点)\s*[:：]\s*(.+)",
    re.IGNORECASE | re.MULTILINE,
)
_BASE_CUT_RE = re.compile(r"[#｜|]")
_EMOJI_RE = re.compile(
    "[\\U0001F000-\\U0001FAFF\\U00002600-\\U000027BF\\U00002B00-\\U00002BFF"
    "\\ufe0f\\u200d\\u24c2\\u00a9\\u00ae]"
)
# 首尾需要剥掉的悬空分隔符（保留中间的 "/"，如「杭州 / 余杭」）。
_DANGLING = " \t\r\n:：-—–,，、;；|｜#/"

# 薪资区间：上界必须带单位，避免把「3-5年」当成薪资。
_RANGE = (
    r"(\d+(?:\.\d+)?)\s*([Kk千万元])?\s*[-~—–至到]\s*"
    r"(\d+(?:\.\d+)?)\s*([Kk千万元])"
)
_SALARY_LABEL_RE = re.compile(
    r"(?:薪资|工资|薪酬|待遇|月薪|日薪|年薪)\s*[:：]?\s*" + _RANGE
)
_SALARY_RANGE_RE = re.compile(_RANGE)

_COMPANY_LABEL_RE = re.compile(r"公司\s*[:：]\s*(.+)")
_COMPANY_CUT_RE = re.compile(r"[#｜|，。]")
_COMPANY_HIRING_RE = re.compile(
    r"([一-鿿A-Za-z0-9()（）·]{2,40}?(?:有限公司|有限责任公司|科技|股份|集团))\s*招聘"
)
# 贪婪匹配，让「深圳某某科技有限公司」保留「有限公司」后缀而不是截到「科技」。
_COMPANY_FIRST_RE = re.compile(
    r"^([一-鿿A-Za-z0-9()（）·]{2,40}(?:有限公司|科技|股份))"
)

_AGENCY_WORDS = ("培训", "包就业", "收费", "押金", "招学徒", "中介", "劳务派遣")
# 这些短语里的「培训」不算中介信号，检索前先从工作副本里删掉。
_BENIGN_TRAINING = ("培训机会", "内部培训", "培训体系", "带薪培训")


def _extract_emails(text: str) -> list[str]:
    """整段扫描邮箱；小写化后按首次出现顺序去重。"""
    seen = set()
    emails = []
    for match in _EMAIL_RE.findall(text):
        email = match.lower()
        if email not in seen:
            seen.add(email)
            emails.append(email)
    return emails


def _extract_base(text: str) -> str:
    """取第一条命中 Base 标签的行；只截到首个分隔符，不切 "/"。"""
    for match in _BASE_RE.finditer(text):
        value = _BASE_CUT_RE.split(match.group(1), 1)[0]
        value = _EMOJI_RE.sub("", value).strip(_DANGLING)
        if value:
            return value
    return ""


def _normalize_salary(match: re.Match) -> str:
    low, low_unit, high, high_unit = match.groups()
    return f"{low}{low_unit or ''}-{high}{high_unit}"


def _extract_salary(text: str) -> str:
    """先认「薪资 / 月薪…」标签，再退回裸区间。"""
    for regex in (_SALARY_LABEL_RE, _SALARY_RANGE_RE):
        match = regex.search(text)
        if match:
            return _normalize_salary(match)
    return ""


def _extract_company(text: str) -> str:
    """按明确模式抽公司名；找不到返回空串，绝不从标题或作者编造。"""
    match = _COMPANY_LABEL_RE.search(text)
    if match:
        value = _COMPANY_CUT_RE.split(match.group(1), 1)[0].strip()
        if value:
            return value

    match = _COMPANY_HIRING_RE.search(text)
    if match:
        return match.group(1).strip()

    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        if any(word in line for word in ("有限公司", "科技", "股份")):
            match = _COMPANY_FIRST_RE.match(line)
            if match:
                return match.group(1).strip()
        break
    return ""


def _extract_agency(text: str) -> list[str]:
    """删掉良性「培训」短语后检索中介词，按首次出现顺序返回。"""
    working = text
    for phrase in _BENIGN_TRAINING:
        working = working.replace(phrase, "")
    found = []
    for word in _AGENCY_WORDS:
        index = working.find(word)
        if index >= 0:
            found.append((index, word))
    return [word for _, word in sorted(found)]


def extract_note(text: str, title: str = "") -> dict:
    """把笔记正文抽成结构化字段；缺失一律返回空值，不抛异常。

    ``title`` 只为接口稳定保留，不参与公司推断。
    """
    text = text or ""
    emails = _extract_emails(text)
    agency_hits = _extract_agency(text)
    return {
        "emails": emails,
        "email": emails[0] if emails else "",
        "base": _extract_base(text),
        "company": _extract_company(text),
        "salary": _extract_salary(text),
        "is_agency": bool(agency_hits),
        "agency_hits": agency_hits,
    }
