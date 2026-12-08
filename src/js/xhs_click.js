/* xhs:click — 定位笔记卡片并返回一个确认落在卡片上的点击坐标。

   直接 Page.navigate 到 /explore/<id> 会 404（缺 xsec_token），唯一可行
   方式是原生鼠标事件点卡片，让 SPA 自己补 token。这里只负责定位，
   不做任何合成点击（合成 click 事件触发不了 SPA 的处理器）。

   小红书的列表滚动发生在外层 div.feeds-page（overflow-y:scroll），
   而且卡片可能比这个容器还高：卡片中心经常落在容器可视区之外，
   直接取卡片中心会点到 header 或别的卡片。所以目标点是
   「卡片 rect ∩ 滚动容器 client rect ∩ 视口」的交集中心；交集为空时
   先调容器 scrollTop，把卡片顶部对齐到容器可视区顶部。最后仍用
   elementFromPoint 自检：命中的元素 closest('section.note-item')
   必须就是目标卡片，否则换候选点，全部失败返回 point_blocked。 */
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

    const intersect = (a, b) => {
      const left = Math.max(a.left, b.left);
      const top = Math.max(a.top, b.top);
      const right = Math.min(a.right, b.right);
      const bottom = Math.min(a.bottom, b.bottom);
      return { left, top, right, bottom, width: right - left, height: bottom - top };
    };

    const findScroller = start => {
      let node = start.parentElement;
      while (node) {
        const scrollHeight = node.scrollHeight || 0;
        const clientHeight = node.clientHeight || 0;
        // clientHeight 为 0 的节点（未布局 / shim 里的 body）不算滚动容器。
        if (clientHeight > 0 && scrollHeight > clientHeight + 10) return node;
        node = node.parentElement;
      }
      return null;
    };

    const clientRect = el => {
      const r = el.getBoundingClientRect();
      const left = r.left + (el.clientLeft || 0);
      const top = r.top + (el.clientTop || 0);
      const width = el.clientWidth || (r.right - r.left);
      const height = el.clientHeight || (r.bottom - r.top);
      return { left, top, right: left + width, bottom: top + height };
    };

    const hitCard = (x, y) => {
      try {
        const el = document.elementFromPoint(x, y);
        return !!(el && el.closest && el.closest('section.note-item') === card);
      } catch (e) {
        return false;
      }
    };

    const candidates = area => {
      const { left, right, top, bottom } = area;
      if (right - left < 4 || bottom - top < 4) return [];
      const cx = (left + right) / 2;
      const cy = (top + bottom) / 2;
      // 先试交集中心，再试下半部，最后试上半部：顶部被吸顶栏挡住时少走两步。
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

    const safeTop = stickyTop();
    const viewport = { left: 0, top: safeTop, right: vw, bottom: vh };
    const scroller = findScroller(card);

    const visibleArea = () => {
      const rect = card.getBoundingClientRect();
      const bounds = scroller ? clientRect(scroller) : viewport;
      return intersect(intersect(rect, bounds), viewport);
    };

    let area = visibleArea();
    if (area.width < 4 || area.height < 4) {
      // 交集为空：卡片完全在容器可视区外（或容器本身不在视口内）。
      if (!scroller) {
        return JSON.stringify({
          ok: false, index, total: cards.length, reason: 'point_blocked',
        });
      }
      const bounds = clientRect(scroller);
      const alignTop = Math.max(bounds.top, safeTop) + 8;
      const scrollTop = scroller.scrollTop || 0;
      const maxScroll = Math.max(0, (scroller.scrollHeight || 0) - (scroller.clientHeight || 0));
      const target = Math.min(
        Math.max(0, scrollTop + (card.getBoundingClientRect().top - alignTop)),
        maxScroll,
      );
      if (typeof scroller.scrollTo === 'function') {
        scroller.scrollTo({ top: target, behavior: 'instant' });
      } else {
        scroller.scrollTop = target;
      }
      area = visibleArea();
    }

    for (const [x, y] of candidates(area)) {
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
