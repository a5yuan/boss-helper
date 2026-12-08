/* xhs:scroll — 三种滚动模式。

   list:     窗口下滚一屏的 80%，触发懒加载。
   detail:   #detail-desc 的正文在一个可滚动祖先里，找到它并 +600。
   position: 返回当前窗口滚动位置，供引擎做回跳检测。 */
(() => {
  try {
    const mode = '__XHS_SCROLL_MODE__';
    if (mode === 'position') {
      return JSON.stringify({ ok: true, scrollTop: Math.round(window.scrollY || 0) });
    }
    if (mode === 'list') {
      const step = Math.round((window.innerHeight || 800) * 0.8);
      window.scrollBy(0, step);
      return JSON.stringify({ ok: true });
    }
    if (mode === 'detail') {
      const desc = document.querySelector('#detail-desc');
      if (!desc) {
        return JSON.stringify({ ok: false, reason: 'no_detail_desc' });
      }
      let node = desc.parentElement;
      while (node) {
        const scrollHeight = node.scrollHeight || 0;
        const clientHeight = node.clientHeight || 0;
        if (scrollHeight > clientHeight) {
          node.scrollTop = (node.scrollTop || 0) + 600;
          return JSON.stringify({ ok: true });
        }
        node = node.parentElement;
      }
      return JSON.stringify({ ok: false, reason: 'no_scrollable_ancestor' });
    }
    return JSON.stringify({ ok: false, reason: 'unknown_mode:' + mode });
  } catch (e) {
    return JSON.stringify({ ok: false, reason: String(e) });
  }
})()
