"""复核页的 DOM 结构约束。

踩过的坑：`#email-modal-title` 原来是 `<h3 id=...>标题 <span id="email-sample">…</span></h3>`，
批量发送时 `title.textContent = ...` 会把 h3 的子节点全删掉，连带 `#email-sample` 一起消失，
下一行 `$('#email-sample').hidden = true` 抛 TypeError → 点「一键发送邮件」毫无反应。
所以：**凡是会被 textContent 改文案的容器，里面不能再挂别的带 id 的元素。**
"""
import os
import unittest
from html.parser import HTMLParser

PAGE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                    "server", "review.html")

VOID = {"br", "img", "input", "meta", "link", "hr", "source", "area", "base", "col", "embed"}


class _Node:
    def __init__(self, tag, attrs, parent=None):
        self.tag = tag
        self.attrs = dict(attrs)
        self.parent = parent
        self.children = []  # _Node

    def walk(self):
        yield self
        for c in self.children:
            yield from c.walk()


class _Tree(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.root = _Node("#root", {})
        self.cur = self.root

    def handle_starttag(self, tag, attrs):
        node = _Node(tag, attrs, self.cur)
        self.cur.children.append(node)
        if tag not in VOID:
            self.cur = node

    def handle_endtag(self, tag):
        n = self.cur
        while n is not None and n.tag != tag:
            n = n.parent
        if n is not None and n.parent is not None:
            self.cur = n.parent


def _load():
    with open(PAGE, "r", encoding="utf-8") as f:
        html = f.read()
    tree = _Tree()
    tree.feed(html)
    return html, tree


class TestReviewMarkup(unittest.TestCase):
    def setUp(self):
        self.html, self.tree = _load()
        self.by_id = {}
        for n in self.tree.root.walk():
            if "id" in n.attrs:
                self.by_id[n.attrs["id"]] = n

    def test_modal_title_is_a_leaf(self):
        """标题容器里不能再挂元素，否则改文案会把它删掉。"""
        title = self.by_id.get("email-modal-title")
        self.assertIsNotNone(title, "找不到 #email-modal-title")
        self.assertEqual(title.children, [], "#email-modal-title 里不该再有子元素")

    def test_sample_badge_survives_title_rewrite(self):
        """示例角标必须是标题的兄弟节点，标题改文案时要能活下来。"""
        title = self.by_id.get("email-modal-title")
        badge = self.by_id.get("email-sample")
        self.assertIsNotNone(badge, "找不到 #email-sample")
        self.assertIs(title.parent, badge.parent, "角标应与标题同级，而不是标题的子节点")

    def test_batch_send_controls_exist(self):
        for ident in ("btn-email-send-all", "email-overlay", "email-body",
                      "email-result", "email-send", "email-send-hint"):
            self.assertIn(ident, self.by_id, f"缺少 #{ident}")

    def test_mail_filter_is_on_by_default(self):
        """ADR-0012 保留无邮箱的笔记，但复核页默认只显示能一键发的。

        判据在列表过滤里（`state.onlyMail`），别让默认值悄悄变回 false ——
        那样「站内联系 / 无联系方式」的笔记又会混进可投队列。
        """
        self.assertIn("onlyMail: true", self.html)
        self.assertIn("btn-only-mail", self.html)
        self.assertIn("if (state.onlyMail && !emailOf(j)) return false;", self.html)

    def test_script_targets_title_span_not_h3(self):
        """脚本改的必须是那个 leaf span，不能再指向带子节点的 h3。"""
        self.assertIn("$('#email-modal-title').textContent", self.html)
        self.assertNotIn('id="email-modal-title">邮件草稿预览 <span', self.html)


if __name__ == "__main__":
    unittest.main()
