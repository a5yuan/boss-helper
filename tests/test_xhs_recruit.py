"""小红书招聘帖判定测试（ADR-0012）。

样本分三类：
1. 真实采集数据里摘出来的正反例（来自 output/xhs/jobs_2026-12-0*.json）
2. 造出来的非标准招聘帖形态（短公告、纯 JD、内推）
3. 造出来的求职者噪音（入职日记、面经、晒 offer、学习路线）

第 1 类保证不退化，第 2/3 类防过拟合 —— 只有真实样本时规则很容易被调成
「只认这两批数据」。
"""
import unittest

from src.xhs.recruit import classify, contact_tier

# (标题, 正文) —— 都应该是招聘帖
RECRUITING = [
    # 完整 JD（12-08 #1）
    ("Agent 后端研发工程师",
     "因业务快速发展，招聘 Agent 后端研发工程师，参与 B 端 / C 端 Agent 产品研发。\n"
     "岗位职责\n参与 B 端 / C 端 Agent 产品后端研发；\n负责 Agent 核心功能、服务及系统能力建设；"),
    # 短公告 + 私信（12-08 #26）
    ("别做AI的旁观者啦！",
     "上海招人啦！\n一起做 AI Native 的实干派！\nTraveloka 上海团队，期待有想法、有实力的你加入。"
     "欢迎私信、内推、转发～"),
    # 短公告 + 邮箱见评论区（12-08 #18）
    ("腾讯混元基模招人",
     "帮师兄扩散\n招聘详情见 p2\n邮箱见评论区，简历请发邮箱"),
    # 短公告 + 我邮箱（造）
    ("内推｜字节 AI Agent 算法岗", "帮朋友内推，简历直接发我邮箱，一周内回复"),
    # 纯 JD，无招募动词（12-08 #20）
    ("Agent开发",
     "1.负责 Agent 体系的核心能力建设与迭代，涵盖 Multi-Agent 框架、Memory 机制、"
     "工具调用与任务执行；\n2.将 Agent 能力落到真实业务场景。"),
    # 岗位清单（造）
    ("小红书招人啦",
     "在招岗位：\n1. Agent 算法工程师\n2. 大模型训练工程师\n地点：北京/上海\n欢迎投递"),
    # 你会/你将型（12-08 #3）
    ("杭州AI团队招人｜FDE技术（Agent方向）",
     "如果你不想只隔着需求文档写代码，可以看看这个岗位。\n"
     "你需要直接和业务、运营站在一起，用 Agent 把这事跑起来。"),
    # 实习生招聘（12-09 #12）
    ("影石 招AI Agent 开发实习生 深圳",
     "#大厂 #ai #开发\n【岗位职责】\n- 搭建 APP 设计稿到前端代码的 AI 还原 Agent\n"
     "- 搭建设计验收走查子 Agent\n简历投递 zhoujin@insta360.com"),
    # 短公告 + 评论区扣字（2026-12-09 闸门实测新样本）
    ("🔥北京丨杭州招----AI全栈Agent🔥",
     "帮一家知名 AI 公司招人，AI 全栈（Agent 方向），北京、杭州都要，急招。\n"
     "干的活很实在：搭多智能体 Agent、搞 RAG、前后端全栈落地。\n"
     "想要这样的你：5 年+，硕士优先，真做过 Agent / RAG 项目。\n"
     "薪资面议，对标一线。评论区扣「AI」，我把完整 JD 发你；简历直接私信我也行。"),
    # 社招 + 你将（2026-12-09 闸门实测新样本）
    ("社招～淘天AI Native团队招 Agent 开发",
     "我们是淘天 B 端商品商家团队，正在打造行业内领先的 AI Native 项目。📮请私戳\n\n"
     "你将做的事：用 Agent 把商家经营中那些重复、繁琐的环节，变成 AI 自动跑起来的链路。\n\n"
     "适合这样的你：\n· 做过 Agent / LLM 应用，懂工具调用、规划、记忆这套\n"
     "· 想把 AI 真正落到复杂业务里\n\n#社招 #Agent开发 #AI招聘"),
    # 只有岗位要求没有「岗位职责」（2026-12-09 闸门实测新样本）
    ("社招急招，AI Native全栈工程师，base深圳",
     "职位描述\n- 从用户问题出发，端到端完成 AI 产品的设计、原型、开发、上线和持续迭代。\n"
     "- 构建面向真实业务的 Agent 系统，处理模型调用、工具执行、上下文、权限、评测。\n"
     "- 参与实时交互链路建设，让语音、模型、工具和 live avatar 低延迟协同。"),
]

# (标题, 正文) —— 都不是招聘帖
NOT_RECRUITING = [
    # 入职日记（12-09 #1）
    ("带大家感受下18k Agent开发真实工作强度！！",
     "入职差不多20天了，工作流程现在也摸透了，说点不包装的大实话。\n"
     "双休18k是真的，崩溃也是真的。"),
    # 入职第一天（12-09 #3）
    ("Agent开发入职第一天😭幻想直接打碎",
     "8:50 坐到工位，mentor 扔来一份飞书文档：搭一个客服 Agent，能查订单、改地址。"),
    # 转行焦虑（12-09 #5）
    ("现在转agent开发还来的及吗？",
     "现在的ai发展太快了，不知道还来不及，又怕学了又过时了！"),
    # 行业分析（12-09 #9）—— 命中「招聘」「HC」但没有岗位结构
    ("Agent开发是陷阱",
     "搬运:\n给准备找实习和明年春招的同学提个醒\n"
     "今年秋招agent其实是陷阱，根本没有多少hc。今年的开发招聘要求就是在往年前端"
     "或者后端基础上加上ai相关。"),
    # 面经（12-09 #11）—— 命中「你会」但是面试提问
    ("杭州小厂Agent开发岗一面",
     "面试时间 2026.11.11 15:00\n1、为什么这个业务需要Agent？\n"
     "2、如果让你重新设计整个Agent架构，你会优先改动哪几个地方？"),
    # 求职帖（12-09 #13）
    ("深职大应届生的AI应用/Agent求职帖，求捞",
     "26 届应届生，坐标深圳，想找一份 AI 应用 / Agent 开发的工作，认真求捞 🙏\n"
     "【关于我】📍 深圳职业技术大学"),
    # 晒 offer（12-09 #22）
    ("十二月的奇迹！收到了23koffer！！",
     "Agent开发岗我面到第二面才反应过来自己哪里答得不好，二面让我现场讲一个"
     "多轮对话的Agent怎么保证状态不丢。手机震了一下，点开是offer邮件。"),
    # 学习路线（12-09 #16）
    ("Agent开发三周实习速成路线",
     "本人情况：agent相关方向零基础，自学30天拿到400/day实习\nDay 0-2：Agent 名词扫盲"),
    # 吐槽（12-09 #25）
    ("做了半年agent应用开发，真心想吐槽几句：",
     "做了半年 AI 应用开发，最大的感受就一句：这行不是框架学得越多越好，"
     "最后还是看你能不能独立的把系统搭稳。"),
    # 面试复盘（12-08 #27）
    ("字节多模态AI Agent面试",
     "去年面节子的第5面，hr反馈面评不错，定级2-2。几个心得：1、互联网大厂喜欢回答结构化。"),
    # 给同行建议的复盘（2026-12-09 闸门实测抓到的误留）
    # 难点：「岗位要求」「你会」让它看起来像 JD，但正文是「我踩过的坑」。
    ("入职agent开发岗一个多月，聊点儿实话",
     "99 年，二本，做了五年前端，9 月 入职，现转了一个多月，分享这些也只是希望我"
     "踩过的坑，帮大家少走一点弯路\n\n第一个坑：一开始根本没搞清，Agent 到底是啥岗位\n"
     "我刚准备看的面经大多在讲：学 LangChain、LangGraph，搭 RAG，做几个 demo。\n"
     "后来投了一圈才发现，根本不是一回事。同样是写Agent 开发，不同公司招的不是同一种人。\n"
     "有的偏模型应用，关心 prompt、Agent 、workflow；有的偏工程落地，更看重服务稳定性。\n"
     "当然，这只是我面了几家之后的感受，不代表所有公司都这样。"),
]


class RecruitingNotesKept(unittest.TestCase):
    def test_all_recruiting_notes_are_kept(self):
        for title, body in RECRUITING:
            with self.subTest(title=title):
                result = classify(body, title)
                self.assertTrue(
                    result["is_recruiting"],
                    f"误杀真招聘帖：{title} | {result['reason']}",
                )


class SeekerNotesRejected(unittest.TestCase):
    def test_all_seeker_notes_are_rejected(self):
        for title, body in NOT_RECRUITING:
            with self.subTest(title=title):
                result = classify(body, title)
                self.assertFalse(
                    result["is_recruiting"],
                    f"放过噪音：{title} | {result['reason']}",
                )


class ContactTier(unittest.TestCase):
    def test_prefers_email_in_body(self):
        self.assertEqual(contact_tier("简历发至 hr@foo.com"), "email")

    def test_accepts_explicit_email_list(self):
        # 已抽取过邮箱时直接用，不用再扫正文
        self.assertEqual(contact_tier("随便写点", ["hr@foo.com"]), "email")

    def test_detects_dm_only(self):
        self.assertEqual(contact_tier("感兴趣私信我"), "dm")

    def test_mentions_email_without_address(self):
        # 「简历发我邮箱」正文里没地址 —— 地址要私下去要，算 dm 不算 none
        self.assertEqual(contact_tier("简历直接发我邮箱"), "dm")

    def test_none_when_no_channel(self):
        self.assertEqual(contact_tier("岗位职责：负责 Agent 平台开发"), "none")


class NeedsContactFlag(unittest.TestCase):
    def test_non_email_recruit_needs_contact(self):
        result = classify("上海招人啦！欢迎私信、内推。", "别做AI的旁观者啦")
        self.assertTrue(result["is_recruiting"])
        self.assertEqual(result["contact_tier"], "dm")
        self.assertTrue(result["needs_contact"])

    def test_email_recruit_does_not_need_contact(self):
        result = classify("岗位职责：做 Agent。简历发至 hr@foo.com", "招 Agent 工程师")
        self.assertTrue(result["is_recruiting"])
        self.assertEqual(result["contact_tier"], "email")
        self.assertFalse(result["needs_contact"])

    def test_rejected_note_never_needs_contact(self):
        # 被排除的笔记不该带「待补联系方式」角标
        result = classify("入职第一天，mentor 扔给我一份文档。", "入职Agent开发第一天")
        self.assertFalse(result["is_recruiting"])
        self.assertFalse(result["needs_contact"])


class EdgeCases(unittest.TestCase):
    def test_empty_note_is_not_recruiting(self):
        self.assertFalse(classify("", "")["is_recruiting"])

    def test_reason_is_human_readable(self):
        """reason 要能直接显示在排除清单里，让人看懂为什么没采。"""
        rejected = classify("入职第一天，mentor 扔给我一份文档。", "入职Agent开发第一天")
        self.assertIn("求职者自述", rejected["reason"])
        kept = classify("岗位职责：做 Agent。简历发至 hr@foo.com", "招 Agent 工程师")
        self.assertIn("招聘帖", kept["reason"])

    def test_scores_are_exposed_for_debugging(self):
        """调规则时要能看到分数，否则不知道阈值该往哪边挪。"""
        result = classify("岗位职责：做 Agent。简历发至 hr@foo.com", "招 Agent 工程师")
        for key in ("hire_score", "intent_score", "struct_score", "seeker_score"):
            self.assertIsInstance(result[key], int)
        self.assertGreater(result["intent_score"], 0)
        self.assertGreater(result["struct_score"], 0)


if __name__ == "__main__":
    unittest.main()
