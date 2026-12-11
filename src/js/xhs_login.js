/* xhs:login — 登录态探针。

   实测未登录时页面有 .login-container；风控拦截会落到 /website-login/error。
   两者都算未登录。非小红书页面一律 unknown，避免在别的站点误报。 */
(() => {
  try {
    const url = (location.href || '').toLowerCase();
    if (!url.includes('xiaohongshu.com')) {
      return JSON.stringify({ state: 'unknown', source: 'not_xiaohongshu' });
    }
    if (url.includes('/website-login')) {
      return JSON.stringify({ state: 'login', source: 'website_login' });
    }
    // App 拦截页（oia.xiaohongshu.com/oia，「下载 App / 在 App 内打开」）：
    // 没有二维码、没有内容，是「需要登录但被 App 墙挡住」的状态，不是已登录。
    // 早先漏判成 in，会跳过扫码直接去搜索 → 必然 0 条。只认 host 避免误伤笔记 URL。
    if (url.includes('oia.xiaohongshu.com')) {
      return JSON.stringify({ state: 'login', source: 'app_wall' });
    }
    if (document.querySelector('.login-container')) {
      return JSON.stringify({ state: 'login', source: 'login_container' });
    }
    return JSON.stringify({ state: 'in', source: 'no_login_container' });
  } catch (e) {
    return JSON.stringify({ state: 'unknown', source: 'error' });
  }
})()
