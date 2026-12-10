"""小红书笔记「这是不是招聘帖」判定 + 投递路径分档。

纯函数模块，只依赖标准库，不做任何 I/O。

## 为什么需要这一层

小红书的搜索结果里，同一个关键词既招来招聘方，也招来大量求职者叙事：
「入职第一天幻想打碎」「18k 工作强度」「收到了 22k offer 好激动」。
这些笔记正文里 Agent / RAG / LangChain 的技术词密度往往比真 JD 还高，
所以靠 AI 匹配度打分排不掉（实测「已入职）Agent开发岗工作有感」拿了 80 分），
必须在采集落盘前先判「这是不是招聘帖」。

## 判据

不看「有没有技术词」，看**谁在说话、说的是什么**：

- 招聘意图（hire）：招聘 / 招人 / 在招 / 内推 / 欢迎投递 / 简历发至 / HC
- 岗位结构（hire）：岗位职责 / 任职要求 / 你会 / 你将 / 负责+编号列表 / 薪资待遇
- 求职者自述（seeker）：求捞 / 已oc / 收到offer / 入职第一天 / 面经 / 吐槽 / 速成路线

求职者信号权重大于招聘信号：招聘方也会用第一人称（「如果你不想只隔着需求
文档写代码」），但**不会**写「我入职第一天 mentor 丢给我一份飞书文档」。

## 投递路径（ADR-0012，2026-12-10 修订）

先只分档、不排除：12-08 那批 28 条真招聘里有 15 条没邮箱（54%），
其中阿里云、腾讯混元都是正经 JD，联系方式截在图片里。

但用户 2026-12-10 拍板改成**硬排除**：没有地址的进不了发送队列，混在复核
列表里只会误点。所以 ``contact_tier`` 仍然照算（排查误杀要看得到分档），
**由调用方按 ``!= "email"`` 丢弃**：

- ``email``：正文里有邮箱，可直接进一键发送队列
- ``dm``：只写「私信 / 评论区 / DD」，走站内联系
- ``none``：正文里没有投递方式（通常在图里），需手动找

两道闸（采集 ``collector`` / AI 阶段 ``pipeline``）都用这一条判据。
"""
import re

# --- 招聘意图：招聘方在「卖岗位」 ---------------------------------------
# 拆成两组：intent（招募动作）+ struct（JD 骨架）。
# 光有 intent 不够 —— 「今年的开发招聘要求就是这样」是分析帖，不是招聘帖。
# 真正的招聘帖几乎必然带 JD 骨架，所以 struct 是判定的必要条件之一。
_INTENT = (
    # 招募动词。排除「招的」：那是「招的同学」这类讨论语气，不是招募。
    (r"招聘|诚招|急招|在招|正在招|招人|招募|招不到人|缺人|扩招|开放招聘", 2),
    # 「招 XX 工程师」：中间可夹英文（招AI Agent 开发实习生），但「招的」后面不是岗位
    (r"招(?!的)\s*[^\n]{0,14}?(?:工程师|设计师|产品经理|运营|实习生|"
     r"专家|架构师|负责人|伙伴)", 2),
    (r"内推|欢迎投递|欢迎私信|欢迎联系|欢迎自荐|欢迎加入|"
     r"期待(?:你|您的)加入|欢迎(?:你|您的)加入", 2),
    # 「简历直接发我邮箱」这类中间夹修饰语的写法很常见，别写死相邻。
    # 但必须带投递目的地（至/到/给/邮箱/@），否则「简历也不再一份投」
    # 这种求职者议论会被误当成投递方式。
    (r"简历[^\n]{0,12}?(?:发|投)(?:至|到|给)[^\n]{0,10}\S", 2),
    (r"简历[^\n]{0,12}?(?:发|投)[^\n]{0,12}?(?:邮箱|@)", 2),
    (r"(?:发|投)简历|投递方式|联系方式|发我邮箱|我邮箱", 2),
    (r"\bHC\b|hc多|hc多多|headcount", 2),
    (r"社招|全职岗位|正式岗|急招岗位|开放.{0,6}岗位|在招岗位", 2),
)

# JD 骨架：招聘帖的结构性证据，分析帖 / 吐槽帖不会有。
_STRUCT = (
    (r"岗位职责|任职要求|职位描述|工作职责|职责描述|任职资格|岗位要求|"
     r"我们希望你|工作内容|岗位介绍|职位详情|职责：", 3),
    # 「在招岗位：1. Agent 算法工程师」——岗位清单也是 JD 骨架
    (r"(?:在招|开放|招聘|热招|以下)岗位\s*[:：]", 3),
    (r"你会|你将|你需要|希望你|要求你|需要你|你将负责|你要做", 2),
    (r"(?:^|\n)\s*\d+[.、)]\s*(?:负责|参与|主导|搭建|设计|完成|构建)", 2),
    (r"薪资|月薪|年薪|待遇|福利|五险|双休|16薪|股权|期权|base地", 1),
    (r"(?:base|Base|BASE)\s*[:：]|工作地点|办公地点|坐标\s*[:：]", 1),
    (r"我们(?:是|在做|正在|在寻找|在招)|关于我们|团队介绍", 1),
)

# --- 求职者自述：只有求职者会这么说话 -----------------------------------
# 权重 3 = 一票否决级别（出现且招聘信号不压倒时直接排除）
_SEEKER = (
    # 一票否决级：明确在找机会 / 已拿到结果
    (r"求捞|求锐评|求指导|求建议|求带|求内推|求offer", 3),
    (r"已oc|oc了|已OC|收到.{0,8}offer|拿到.{0,8}offer|"
     r"offer.{0,6}(?:好激动|开心|激动|终于)", 3),
    (r"入职第[一二三四五六七八九十\d]+(?:天|周|月)|入职.{0,3}(?:第一天|day\d)", 3),
    (r"(?:我|本人).{0,4}入职|入职.{0,6}(?:第[一二三四五六七八九十\d]|已经|快)", 2),
    # 叙事与情绪
    (r"面经|面试复盘|面试题|(?:^|\n).{0,6}[一二三四五]面.{0,4}[：:问]|"
     r"面(?:了|到).{0,8}(?:第.{0,2}面|面试)", 2),
    # 面试复盘里的提问句式：「如果让你…你会怎么」「你打算怎么设计」
    # 这类句式在面经里成串出现，招聘帖的 JD 不会用假设语气问候选人。
    (r"如果(?:让你|你来|由你).{0,20}(?:你会|怎么|如何)", 3),
    (r"面试时间|面试官|面完|挂了|凉了|过了吗|等结果", 2),
    (r"^\s*\d+[、.）)]\s*.{0,40}[？?]\s*$", 2),
    (r"吐槽|落差|陷阱|劝退|后悔|说点|有感|感想|真实感受|兵荒马乱|"
     r"幻想.{0,4}(?:打碎|破灭)", 2),
    (r"还来得及|来得及吗|要不要转|该不该|要不要学|值不值得", 2),
    (r"速成|自学|学习路线|转行|零基础|培训班|上岸", 2),
    (r"(?:工作)?强度(?:令人|真|有点|很)|打工的?人太多|根本原因", 2),
    # 第一人称日常：招聘方不会写自己的工位日常
    (r"我(?:今天|昨天|当时|心里|坐在|早上|晚上|到工位|打开)", 2),
    (r"mentor\s*(?:丢|扔|给|帮|让|直接)", 2),
    (r"到工位|打卡|站会|开站会|加班到", 2),
    # 给同行建议的口吻：求职者复盘才会这么写，招聘方对候选人不这样说话
    (r"帮(?:大家|你们|各位|后来人)[^\n]{0,6}(?:少走|避坑|少踩|参考)", 3),
    (r"我(?:踩|走过|踩过)的?坑|少走(?:一点|些)?弯路|给(?:大家|你们)提个醒", 2),
    (r"个人(?:经历|感受|经验)[^\n]{0,6}(?:分享|总结)|仅供参考", 2),
    # 自我介绍式的身份开场：「99 年，二本，做了五年前端」
    (r"^\s*\d{2}\s*年[，,][^\n]{0,30}(?:本科|大专|硕士|二本|双非|毕业)", 2),
)

# --- 投递路径分档 -------------------------------------------------------
_EMAIL_RE = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}")
_DM_RE = re.compile(
    r"私信|私聊|私我|滴滴|DD|dd我|评论区|留言|站内信|戳我|主页|简介|"
    r"扫码|二维码|加我|微信|vx|VX|Vx|"
    # 提到邮箱但正文里没给出地址（「简历发我邮箱」「邮箱见评论区」），
    # 仍算站内联系：地址要私下去要。
    r"发我邮箱|我邮箱|邮箱见|邮箱在"
)
# 正文把关键信息指向图片：联系方式大概率在图里
_IMAGE_HINT_RE = re.compile(
    r"见\s*[PpP图]\s*\d|见图|如图|图中|图片里|详情见|岗位见|看\s*[PpP]\s*\d|截图"
)

# 招聘意图分达到这个值才算招聘帖
_INTENT_THRESHOLD = 2
# JD 骨架分达到这个值，说明正文是岗位描述而不是叙事
_STRUCT_THRESHOLD = 2
# 求职者分达到这个值且不低于招聘分，判为求职帖
_SEEKER_THRESHOLD = 3


def _score(text: str, patterns) -> tuple[int, list[str]]:
    """返回 (加权总分, 命中短语列表)。"""
    total = 0
    hits: list[str] = []
    for pattern, weight in patterns:
        match = re.search(pattern, text)
        if match:
            total += weight
            hits.append(match.group(0).strip()[:16])
    return total, hits


def contact_tier(text: str, emails: list[str] | None = None) -> str:
    """投递路径分档：``email`` / ``dm`` / ``none``。

    邮箱优先；没有邮箱但有私信类字样算 ``dm``；都没有算 ``none``。
    """
    if emails:
        return "email"
    if _EMAIL_RE.search(text or ""):
        return "email"
    if _DM_RE.search(text or ""):
        return "dm"
    return "none"


def classify(text: str, title: str = "") -> dict:
    """判定一条小红书笔记是不是招聘帖。

    返回::

        {
          "is_recruiting": bool,
          "reason": str,        # 给人看的一句话结论
          "hire_score": int,
          "seeker_score": int,
          "hire_hits": [...],
          "seeker_hits": [...],
          "contact_tier": "email" | "dm" | "none",
          "needs_contact": bool,  # True = 保留但需手动找联系方式
        }
    """
    body = text or ""
    # 标题里也常有「招人」「求捞」，但不拿它当正文结构信号，
    # 所以拼进去后靠权重区分：标题只有一句话，长正文才有编号 JD。
    haystack = f"{title or ''}\n{body}"

    intent_score, intent_hits = _score(haystack, _INTENT)
    struct_score, struct_hits = _score(haystack, _STRUCT)
    seeker_score, seeker_hits = _score(haystack, _SEEKER)
    hire_score = intent_score + struct_score

    # 判定：先看求职者信号，再看招聘证据。
    # 招聘证据有两条互不依赖的路 —— 真招聘帖形态不统一：
    #   A. 完整 JD：有招募动作 + 有岗位职责结构（长文招聘帖）
    #   B. 短公告：只有招募动作，但给了投递路径（「帮师兄扩散，详情见 P2，
    #      邮箱见评论区」这类 100 字帖子，JD 在图里）
    # 纯 JD 无招募词（「1.负责 Agent 体系…」）也算：struct 高就够。
    #
    # 反面例子「Agent开发是陷阱」：命中「招聘」「HC」但正文全在议论行业，
    # 既没有岗位职责结构，也没有任何投递路径 —— 靠 tier=='none' 挡掉。
    tier = contact_tier(body)
    has_jd = struct_score >= _STRUCT_THRESHOLD
    has_intent = intent_score >= _INTENT_THRESHOLD
    seeker_dominant = seeker_score >= _SEEKER_THRESHOLD and seeker_score >= hire_score

    if seeker_dominant:
        rejected, reason = True, "求职者自述：" + "、".join(seeker_hits[:3])
    elif not has_intent and not has_jd:
        rejected, reason = True, "无招募动作也无岗位描述"
    elif has_intent and has_jd:
        rejected, reason = False, "招聘帖（完整 JD）：" + "、".join((intent_hits + struct_hits)[:3])
    elif has_jd:
        # 只有 JD 骨架，没有招募动词：正文本身就是岗位描述，收下
        rejected, reason = False, "招聘帖（纯 JD）：" + "、".join(struct_hits[:3])
    elif tier != "none":
        # 只有招募动词 + 投递路径：短公告型招聘帖
        rejected, reason = False, "招聘帖（短公告）：" + "、".join(intent_hits[:3])
    else:
        # 只有招募动词，没有任何投递路径：多半是在议论招聘的分析帖
        rejected, reason = True, "只议论招聘、无岗位描述也无投递路径"

    return {
        "is_recruiting": not rejected,
        "reason": reason,
        "hire_score": hire_score,
        "intent_score": intent_score,
        "struct_score": struct_score,
        "seeker_score": seeker_score,
        "hire_hits": (intent_hits + struct_hits)[:6],
        "seeker_hits": seeker_hits[:6],
        "contact_tier": tier,
        "needs_contact": (not rejected) and tier != "email",
    }


__all__ = ["classify", "contact_tier"]
