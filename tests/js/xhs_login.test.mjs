import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import vm from 'node:vm';
import { el, makeDocument } from './dom.mjs';
import { runProbe, JS_DIR } from './run.mjs';

const PROBE = 'xhs_login.js';
const XHS = 'https://www.xiaohongshu.com/search_result?keyword=AI&type=51';

test('正常：登录后没有 .login-container 报 in', () => {
  const result = runProbe(PROBE, { document: makeDocument(), href: XHS });

  assert.deepEqual(result, { state: 'in', source: 'no_login_container' });
});

test('登录容器存在：报 login / login_container', () => {
  const document = makeDocument([el('div', { className: 'login-container' })]);

  const result = runProbe(PROBE, { document, href: XHS });

  assert.deepEqual(result, { state: 'login', source: 'login_container' });
});

test('风控跳转：/website-login 报 login', () => {
  const result = runProbe(PROBE, {
    document: makeDocument(),
    href: 'https://www.xiaohongshu.com/website-login',
  });

  assert.deepEqual(result, { state: 'login', source: 'website_login' });
});

test('风控跳转：/website-login/error 同样报 login', () => {
  const result = runProbe(PROBE, {
    document: makeDocument(),
    href: 'https://www.xiaohongshu.com/website-login/error?error_code=300012',
  });

  assert.deepEqual(result, { state: 'login', source: 'website_login' });
});

test('App 拦截页：oia.xiaohongshu.com 报 login / app_wall', () => {
  // 实测：旧的 /website-login 现在被 302 到 oia.xiaohongshu.com/oia（下载 App 页，
  // 无二维码）。早先漏判成 in 会跳过扫码直接搜索 → 必然 0 条。
  const result = runProbe(PROBE, {
    document: makeDocument(),
    href: 'https://oia.xiaohongshu.com/oia',
  });

  assert.deepEqual(result, { state: 'login', source: 'app_wall' });
});

test('结构变了：非小红书页面报 unknown / not_xiaohongshu', () => {
  const result = runProbe(PROBE, {
    document: makeDocument(),
    href: 'https://www.zhipin.com/web/geek/job',
  });

  assert.deepEqual(result, { state: 'unknown', source: 'not_xiaohongshu' });
});

test('异常：location 读不到时返回 unknown / error', () => {
  const location = {};
  Object.defineProperty(location, 'href', {
    get() { throw new Error('boom'); },
  });
  const code = fs.readFileSync(path.join(JS_DIR, PROBE), 'utf8');
  const raw = vm.runInNewContext(code, {
    window: {},
    document: makeDocument(),
    location,
  });

  assert.deepEqual(JSON.parse(raw), { state: 'unknown', source: 'error' });
});
