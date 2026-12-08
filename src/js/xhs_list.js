/* xhs:list — 扫描小红书搜索结果页的笔记卡片。

   实测选择器：section.note-item，首屏约 22 张。卡片里有一个
   a[href="/explore/<noteId>"]，它是 display:none，但 href 属性还在；
   卡片没有 __vue__ 实例，只能读 DOM。note id 由 Python 侧从 href 正则解析，
   这样「缺 href 就跳过该卡」可以在 Python 测试里直接验证。 */
(() => {
  try {
    const cards = Array.from(document.querySelectorAll('section.note-item'));
    const items = cards.map((card, index) => {
      const link = card.querySelectorAll('a[href*="/explore/"]')[0];
      const titleEl = card.querySelector('a.title') || card.querySelector('.title');
      const authorEl = card.querySelector('.author .name')
        || card.querySelector('.author-wrapper .name');
      return {
        href: link && link.getAttribute('href') ? link.getAttribute('href') : '',
        title: titleEl ? (titleEl.innerText || '') : '',
        author: authorEl ? (authorEl.innerText || '') : '',
        text: (card.innerText || '').slice(0, 200),
        index,
      };
    });
    return JSON.stringify({ ok: true, items, total: cards.length });
  } catch (e) {
    return JSON.stringify({ ok: false, items: [], total: 0, reason: String(e) });
  }
})()
