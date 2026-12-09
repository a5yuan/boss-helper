"""按发件邮箱域名推导 SMTP 服务器。

绝大多数人用的是那几个固定服务商，让人手填服务器地址纯属折磨。
认不出来才让他手填 —— 而且要说清楚「没认出」，不能悄悄给个默认值，
否则表现是「连不上」而不是「你没填服务器」，排查方向全错。
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class SmtpPreset:
    host: str
    port: int
    # True = SMTP_SSL（465），False = STARTTLS（587）
    use_tls: bool
    # 界面上教用户拿授权码的步骤；没有就只给一个通用链接
    help_text: str = ""
    help_url: str = ""


# 端口决定连接方式，不是偏好：465 是隐式 TLS，587 是显式 STARTTLS。
# 填错的表现是超时，不是认证失败 —— 这个区别决定了用户会不会怀疑密码。
_PRESETS: dict[str, SmtpPreset] = {
    "qq.com": SmtpPreset(
        "smtp.qq.com", 465, True,
        "QQ 邮箱：设置 → 账户 → 开启「POP3/SMTP 服务」→ 生成授权码",
        "https://service.mail.qq.com/detail/0/75"),
    "foxmail.com": SmtpPreset(
        "smtp.qq.com", 465, True,
        "Foxmail 邮箱走腾讯的服务器，授权码在 QQ 邮箱设置里生成",
        "https://service.mail.qq.com/detail/0/75"),
    "163.com": SmtpPreset(
        "smtp.163.com", 465, True,
        "163 邮箱：设置 → POP3/SMTP/IMAP → 开启服务 → 设置客户端授权密码",
        "https://help.mail.163.com/faqDetail.do?code=d7a5dc8471cd0c0e8b4b8f4f8e49998b374173cfe9171305fa1ce630d7f67ac2"),
    "126.com": SmtpPreset(
        "smtp.126.com", 465, True,
        "126 邮箱：设置 → POP3/SMTP/IMAP → 开启服务 → 设置客户端授权密码",
        "https://help.mail.163.com/faqDetail.do?code=d7a5dc8471cd0c0e8b4b8f4f8e49998b374173cfe9171305fa1ce630d7f67ac2"),
    "yeah.net": SmtpPreset(
        "smtp.yeah.net", 465, True,
        "yeah.net 邮箱：设置 → POP3/SMTP/IMAP → 开启服务 → 设置客户端授权密码"),
    "sina.com": SmtpPreset("smtp.sina.com", 465, True,
                           "新浪邮箱：设置 → 客户端设置 → 开启 SMTP 服务"),
    "139.com": SmtpPreset("smtp.139.com", 465, True,
                          "139 邮箱：设置 → 账户 → 开启 SMTP 服务"),
    "aliyun.com": SmtpPreset("smtp.aliyun.com", 465, True,
                             "阿里邮箱：设置 → 账户 → 开启 SMTP 服务"),
    "gmail.com": SmtpPreset(
        "smtp.gmail.com", 587, False,
        "Gmail：开启两步验证 → 生成「应用专用密码」（普通密码不行）",
        "https://support.google.com/accounts/answer/185833"),
    "outlook.com": SmtpPreset("smtp.office365.com", 587, False,
                              "Outlook：设置 → 邮件 → 同步电子邮件 → 开启 SMTP",
                              "https://support.microsoft.com/zh-cn/office/"
                              "c82f72d2-97cf-4fa7-8c9a-66e9e2c14e2e"),
    "hotmail.com": SmtpPreset("smtp.office365.com", 587, False,
                              "Hotmail 走微软的服务器，与 Outlook 相同"),
    "live.com": SmtpPreset("smtp.office365.com", 587, False,
                           "Live 邮箱走微软的服务器，与 Outlook 相同"),
}

# 认不出域名时给一个通用入口，而不是让用户去搜
GENERIC_HELP_URL = "https://www.baidu.com/s?wd=%E9%82%AE%E7%AE%B1+%E5%BC%80%E5%90%AF+SMTP+%E6%8E%88%E6%9D%83%E7%A0%81"

DEFAULT_PORT = 465
DEFAULT_HOST = ""


def domain_of(email: str) -> str:
    """取邮箱域名（小写）。不合法的邮箱返回空串。"""
    text = str(email or "").strip().lower()
    if "@" not in text:
        return ""
    local, _, domain = text.rpartition("@")
    if not local or not domain or "." not in domain:
        return ""
    return domain


def preset_for(email: str) -> SmtpPreset | None:
    """按邮箱域名找预设。认不出返回 None —— 调用方据此让用户手填。"""
    domain = domain_of(email)
    if not domain:
        return None
    preset = _PRESETS.get(domain)
    if preset:
        return preset
    # 子域名也认：mail.qq.com / vip.163.com 这类
    for suffix, item in _PRESETS.items():
        if domain.endswith("." + suffix):
            return item
    return None


def suggest(email: str) -> dict:
    """给前端用的推导结果。认不出时 ``recognized=False``，不要瞎猜服务器。"""
    preset = preset_for(email)
    if preset is None:
        return {
            "recognized": False,
            "host": "",
            "port": DEFAULT_PORT,
            "use_tls": True,
            "help_text": "没认出这个邮箱服务商，请手动填写 SMTP 服务器（一般在邮箱设置的"
                         "「POP3/SMTP/IMAP」里能查到）",
            "help_url": GENERIC_HELP_URL,
        }
    return {
        "recognized": True,
        "host": preset.host,
        "port": preset.port,
        "use_tls": preset.use_tls,
        "help_text": preset.help_text,
        "help_url": preset.help_url or GENERIC_HELP_URL,
    }
