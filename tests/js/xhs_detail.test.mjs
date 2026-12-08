import test from 'node:test';
import assert from 'node:assert/strict';
import { el, makeDocument } from './dom.mjs';
import { runProbe } from './run.mjs';

const PROBE = 'xhs_detail.js';
const HREF = 'https://www.xiaohongshu.com/explore/abc123';

function page(descText, { title = '', bodyText = '' } = {}) {
  const children = [];
  if (descText !== null) {
    children.push(el('div', { id: 'detail-desc', text: descText }));
  }
  if (bodyText) {
    children.push(el('div', { className: 'footer', text: bodyText }));
  }
  const document = makeDocument(children);
  document.title = title;
  return document;
}

test('正常：只从 #detail-desc 读正文，诱饵节点不产生文本', () => {
  const document = page('招聘 AI 工程师，邮箱 hi@example.com', { title: 'AI 招聘笔记' });
  document.body.append(el('div', { className: 'decoy', text: '诱饵正文' }));

  const result = runProbe(PROBE, { document, href: HREF });

  assert.deepEqual(result, {
    ok: true,
    text: '招聘 AI 工程师，邮箱 hi@example.com',
    app_wall: false,
    title: 'AI 招聘笔记',
    url: HREF,
  });
});

test('缺正文：没有 #detail-desc 时 text 为空串，诱饵节点不算正文', () => {
  const document = page(null);
  document.body.append(el('div', { className: 'decoy', text: '诱饵正文' }));

  const result = runProbe(PROBE, { document, href: HREF });

  assert.equal(result.text, '');
  assert.equal(result.app_wall, false);
});

test('App 墙：正文命中「当前笔记暂时无法浏览」即 app_wall:true', () => {
  const document = page('当前笔记暂时无法浏览，请打开小红书App扫码查看');

  const result = runProbe(PROBE, { document, href: HREF });

  assert.equal(result.app_wall, true);
  assert.match(result.text, /暂时无法浏览/);
});

test('App 墙：正文为空时看 body，且只认更具体的扫码文案', () => {
  const document = page('', { bodyText: '当前笔记暂时无法浏览，请打开小红书App扫码查看' });

  const result = runProbe(PROBE, { document, href: HREF });

  assert.equal(result.app_wall, true);
});

test('App 墙误判防护：正文为空时底部「打开小红书App」不算墙', () => {
  const document = page('', { bodyText: '打开小红书App，发现更多精彩' });

  const result = runProbe(PROBE, { document, href: HREF });

  assert.equal(result.app_wall, false);
});

test('App 墙误判防护：正文非空时底部文案不影响判断', () => {
  const document = page('正常招聘正文', { bodyText: '打开小红书App，发现更多精彩' });

  const result = runProbe(PROBE, { document, href: HREF });

  assert.equal(result.text, '正常招聘正文');
  assert.equal(result.app_wall, false);
});

test('结构变了：document.body 不存在时仍返回 ok，不抛异常', () => {
  const document = makeDocument();
  delete document.body;

  const result = runProbe(PROBE, { document, href: HREF });

  assert.equal(result.ok, true);
  assert.equal(result.text, '');
  assert.equal(result.app_wall, false);
});
