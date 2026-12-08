/* xhs:detail — 读取笔记正文。

   正文节点是 #detail-desc，取 innerText。正文里出现「当前笔记暂时无法浏览」
   或「打开小红书App」时说明网页端看不了，归类为 App 墙（skip）。
   正文为空时才看 document.body，且只认更具体的文案，避免页面底部常驻的
   「打开小红书App」造成误判。 */
(() => {
  try {
    const descEl = document.querySelector('#detail-desc');
    const text = descEl ? (descEl.innerText || '') : '';
    let appWall = false;
    if (text) {
      appWall = /当前笔记暂时无法浏览|打开小红书App/.test(text);
    } else {
      const bodyText = (document.body && document.body.innerText) || '';
      appWall = /当前笔记暂时无法浏览|请打开小红书App扫码查看/.test(bodyText);
    }
    return JSON.stringify({
      ok: true,
      text,
      app_wall: appWall,
      title: document.title || '',
      url: location.href || '',
    });
  } catch (e) {
    return JSON.stringify({ ok: false, text: '', app_wall: false, title: '', url: '', reason: String(e) });
  }
})()
