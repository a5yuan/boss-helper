/* xhs:click — 对笔记封面派发合成鼠标事件，触发 SPA 打开详情。

   实测（真实登录页面）：
   - cards[i].click() 无效：URL 不变，也没有详情节点。
   - 对封面的 a 元素依次 dispatch mousedown / mouseup / click 成功：
     URL 变成 /explore/<id>?xsec_token=...，#detail-desc 出现。
   - 这个瀑布流是 JS 计算布局的：22 张卡片的 getBoundingClientRect 和
     CDP DOM.getBoxModel 全部返回同一个坐标 (24,217)，
     elementFromPoint 在卡片位置只返回 HTML 根节点。坐标不可信，
     所以不走坐标点击，也不做 elementFromPoint 自检。

   封面选择器三级回退：a.cover → a → section 本身。
   返回封面 rect 中心，仅供 Python 侧在合成事件失效时做一次原生点击兜底。 */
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
    let cover = 'a.cover';
    let target = card.querySelector('a.cover');
    if (!target) {
      cover = 'a';
      target = card.querySelector('a');
    }
    if (!target) {
      cover = 'section';
      target = card;
    }

    const r = target.getBoundingClientRect();
    const x = r.left + r.width / 2;
    const y = r.top + r.height / 2;
    const types = ['mousedown', 'mouseup', 'click'];
    for (const type of types) {
      target.dispatchEvent(new MouseEvent(type, {
        bubbles: true,
        cancelable: true,
        clientX: x,
        clientY: y,
        button: 0,
      }));
    }
    return JSON.stringify({
      ok: true, index, total: cards.length, cover, x, y, dispatched: types,
    });
  } catch (e) {
    return JSON.stringify({ ok: false, index: -1, total: 0, reason: String(e) });
  }
})()
