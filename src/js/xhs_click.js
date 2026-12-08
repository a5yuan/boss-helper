/* xhs:click — 定位笔记卡片并返回一个确认落在卡片上的点击坐标。

   直接 Page.navigate 到 /explore/<id> 会 404（缺 xsec_token），唯一可行
   方式是原生鼠标事件点卡片，让 SPA 自己补 token。这里只负责定位，
   不做任何合成点击（合成 click 事件触发不了 SPA 的处理器）。

   scrollIntoView 可能把卡片滚到吸顶搜索栏底下，所以坐标必须用
   elementFromPoint 自检：命中的元素 closest('section.note-item')
   必须就是目标卡片。被遮挡时在可见交集里换候选点，仍不行就返回
   point_blocked，绝不盲点。 */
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
    const vw = window.innerWidth || 1024;
    const vh = window.innerHeight || 768;

    const stickyTop = () => {
      let top = 0;
      try {
        const overlays = document.querySelectorAll(
          'header, [class*="header"], [class*="top"], [class*="nav"]');
        for (const el of overlays) {
          const r = el.getBoundingClientRect();
          if (!(r.width > 0 && r.height > 0) || r.top > 0 || r.bottom <= 0) continue;
          let position = '';
          try {
            position = window.getComputedStyle
              ? (window.getComputedStyle(el).position || '')
              : '';
          } catch (e) {
            position = '';
          }
          if (position === 'fixed' || position === 'sticky') {
            top = Math.max(top, r.bottom);
          }
        }
      } catch (e) {
        top = 0;
      }
      return Math.max(0, Math.min(top, vh - 1));
    };

    const hitCard = (x, y) => {
      try {
        const el = document.elementFromPoint(x, y);
        return !!(el && el.closest && el.closest('section.note-item') === card);
      } catch (e) {
        return false;
      }
    };

    const candidates = (r, safeTop) => {
      const left = Math.max(r.left, 0);
      const right = Math.min(r.right, vw);
      const top = Math.max(r.top, safeTop);
      const bottom = Math.min(r.bottom, vh);
      if (right - left < 4 || bottom - top < 4) return [];
      const cx = (left + right) / 2;
      const cy = (top + bottom) / 2;
      // 先试中心，再试下半部，最后试上半部：顶部被吸顶栏挡住时少走两步。
      const points = [
        [cx, cy],
        [left + (right - left) * 0.25, top + (bottom - top) * 0.75],
        [left + (right - left) * 0.75, top + (bottom - top) * 0.75],
        [left + (right - left) * 0.25, top + (bottom - top) * 0.25],
        [left + (right - left) * 0.75, top + (bottom - top) * 0.25],
      ];
      const seen = new Set();
      return points.map(([x, y]) => [Math.round(x), Math.round(y)])
        .filter(([x, y]) => {
          const key = x + ',' + y;
          if (seen.has(key)) return false;
          seen.add(key);
          return true;
        });
    };

    let safeTop = stickyTop();
    let rect = card.getBoundingClientRect();
    const fullyVisible = rect.top >= safeTop && rect.bottom <= vh
      && rect.left >= 0 && rect.right <= vw;
    if (!fullyVisible && card.scrollIntoView) {
      card.scrollIntoView({ block: 'center', inline: 'nearest', behavior: 'instant' });
      safeTop = stickyTop();
      rect = card.getBoundingClientRect();
    }

    for (const [x, y] of candidates(rect, safeTop)) {
      if (hitCard(x, y)) {
        return JSON.stringify({ ok: true, index, total: cards.length, x, y });
      }
    }
    return JSON.stringify({
      ok: false, index, total: cards.length, reason: 'point_blocked',
    });
  } catch (e) {
    return JSON.stringify({ ok: false, index: -1, total: 0, reason: String(e) });
  }
})()
