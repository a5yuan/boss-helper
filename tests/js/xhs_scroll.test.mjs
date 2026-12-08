import test from 'node:test';
import assert from 'node:assert/strict';
import { el, makeDocument } from './dom.mjs';
import { runProbe } from './run.mjs';

const PROBE = 'xhs_scroll.js';
const subs = mode => ({ '__XHS_SCROLL_MODE__': mode });

test('list：窗口下滚一屏的 80%', () => {
  const scrolls = [];
  const result = runProbe(PROBE, {
    document: makeDocument(),
    subs: subs('list'),
    windowExtras: { innerHeight: 1000, scrollBy: (x, y) => scrolls.push([x, y]) },
  });

  assert.deepEqual(result, { ok: true });
  assert.deepEqual(scrolls, [[0, 800]]);
});

test('list：innerHeight 缺失时按 800 兜底', () => {
  const scrolls = [];
  const result = runProbe(PROBE, {
    document: makeDocument(),
    subs: subs('list'),
    windowExtras: { scrollBy: (x, y) => scrolls.push([x, y]) },
  });

  assert.deepEqual(result, { ok: true });
  assert.deepEqual(scrolls, [[0, 640]]);
});

test('position：返回圆整后的 scrollY', () => {
  const result = runProbe(PROBE, {
    document: makeDocument(),
    subs: subs('position'),
    windowExtras: { scrollY: 321.6 },
  });

  assert.deepEqual(result, { ok: true, scrollTop: 322 });
});

test('position：scrollY 缺失时返回 0', () => {
  const result = runProbe(PROBE, {
    document: makeDocument(),
    subs: subs('position'),
    windowExtras: {},
  });

  assert.deepEqual(result, { ok: true, scrollTop: 0 });
});

test('detail：从 #detail-desc 向上找到第一个可滚动祖先并 +600', () => {
  const desc = el('div', { id: 'detail-desc', text: '正文' });
  const panel = el('div', { className: 'note-scroll', scrollHeight: 5000, scrollTop: 100 });
  panel.clientHeight = 300;
  panel.append(desc);
  const document = makeDocument([panel]);

  const result = runProbe(PROBE, { document, subs: subs('detail') });

  assert.deepEqual(result, { ok: true });
  assert.equal(panel.scrollTop, 700);
});

test('detail：跳过不可滚动的中间层，落到更外层的滚动容器', () => {
  const desc = el('div', { id: 'detail-desc', text: '正文' });
  const wrapper = el('div', { className: 'wrapper', scrollHeight: 1000 });
  wrapper.clientHeight = 1000;
  const panel = el('div', { className: 'note-scroll', scrollHeight: 5000 });
  panel.clientHeight = 300;
  wrapper.append(desc);
  panel.append(wrapper);
  const document = makeDocument([panel]);

  const result = runProbe(PROBE, { document, subs: subs('detail') });

  assert.deepEqual(result, { ok: true });
  assert.equal(wrapper.scrollTop, 0);
  assert.equal(panel.scrollTop, 600);
});

test('detail：没有 #detail-desc 时返回 ok:false，不抛异常', () => {
  const result = runProbe(PROBE, { document: makeDocument(), subs: subs('detail') });

  assert.deepEqual(result, { ok: false, reason: 'no_detail_desc' });
});

test('结构变了：window.scrollBy 抛异常时返回 ok:false 而不是抛', () => {
  const result = runProbe(PROBE, {
    document: makeDocument(),
    subs: subs('list'),
    windowExtras: { scrollBy: () => { throw new Error('boom'); } },
  });

  assert.equal(result.ok, false);
  assert.match(result.reason, /boom/);
});
