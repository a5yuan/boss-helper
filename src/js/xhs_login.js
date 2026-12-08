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
    if (document.querySelector('.login-container')) {
      return JSON.stringify({ state: 'login', source: 'login_container' });
    }
    return JSON.stringify({ state: 'in', source: 'no_login_container' });
  } catch (e) {
    return JSON.stringify({ state: 'unknown', source: 'error' });
  }
})()
