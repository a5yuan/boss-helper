/* xhs:click — 定位笔记卡片并返回卡片中心坐标。

   直接 Page.navigate 到 /explore/<id> 会 404（缺 xsec_token），唯一可行
   方式是原生鼠标事件点卡片，让 SPA 自己补 token。这里只负责定位，
   不做任何合成点击（合成 click 事件触发不了 SPA 的处理器）。 */
(() => {
  try {
    const id = __NOTE_ID__;
    const cards = Array.from(document.querySelectorAll('section.note-item'));
    const index = cards.findIndex(card => {
      const link = card.querySelectorAll('a[href*="/explore/"]')[0];
      const href = link ? (link.getAttribute('href') || '') : '';
      const match = /\/explore\/([^/?#]+)/.exec(href);
      return !!match && match[1] === id;
    });
    if (index < 0) {
      return JSON.stringify({ ok: false, index: -1, total: cards.length, reason: 'card_not_found' });
    }
    const card = cards[index];
    card.scrollIntoView({ block: 'center' });
    const r = card.getBoundingClientRect();
    return JSON.stringify({
      ok: true,
      index,
      total: cards.length,
      x: Math.round(r.left + r.width / 2),
      y: Math.round(r.top + r.height / 2),
    });
  } catch (e) {
    return JSON.stringify({ ok: false, index: -1, total: 0, reason: String(e) });
  }
})()
