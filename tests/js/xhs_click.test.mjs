import test from 'node:test';
import assert from 'node:assert/strict';
import { el, makeDocument } from './dom.mjs';
import { runProbe } from './run.mjs';

const PROBE = 'xhs_click.js';
const subs = id => ({ '__NOTE_ID__': JSON.stringify(id) });
const VIEWPORT = { innerWidth: 824, innerHeight: 798 };

function card(href, rect) {
  return el('section', {
    className: 'note-item',
    rect,
    children: [el('a', { attrs: { href } })],
  });
}

function scroller(rect, { clientHeight = 281, clientWidth = 824, scrollHeight = 2000 } = {}) {
  const box = el('div', { className: 'feeds-page', rect });
  box.clientHeight = clientHeight;
  box.clientWidth = clientWidth;
  box.scrollHeight = scrollHeight;
  return box;
}

test('正常：按 note id 找到卡片，返回圆整后的中心坐标', () => {
  const first = card('/explore/abc123', { left: 100, top: 50, width: 200, height: 40 });
  const second = card('/explore/def456', { left: 10, top: 10, width: 100, height: 20 });
  const document = makeDocument([first, second]);

  const result = runProbe(PROBE, { document, subs: subs('def456'), windowExtras: VIEWPORT });

  assert.deepEqual(result, { ok: true, index: 1, total: 2, x: 60, y: 20 });
  assert.equal(second.scrolledIntoView, 0);
  assert.equal(first.scrolledIntoView, 0);
});

test('href 带 query 时仍能匹配 note id', () => {
  const document = makeDocument([card('/explore/xyz?xsec_token=t', { width: 40, height: 20 })]);

  const result = runProbe(PROBE, { document, subs: subs('xyz'), windowExtras: VIEWPORT });

  assert.equal(result.ok, true);
  assert.equal(result.index, 0);
});

test('精确匹配：href 里的 note id 更长时不能点错卡片', () => {
  const document = makeDocument([
    card('/explore/abc1234', { width: 40, height: 20 }),
    card('/explore/def456', { width: 40, height: 20 }),
  ]);

  const result = runProbe(PROBE, { document, subs: subs('abc123'), windowExtras: VIEWPORT });

  assert.deepEqual(result, { ok: false, index: -1, total: 2, reason: 'card_not_found' });
});

test('缺卡片：找不到 note id 时返回 ok:false / card_not_found', () => {
  const document = makeDocument([card('/explore/abc123')]);

  const result = runProbe(PROBE, { document, subs: subs('NOPE'), windowExtras: VIEWPORT });

  assert.deepEqual(result, { ok: false, index: -1, total: 1, reason: 'card_not_found' });
});

test('空列表：没有卡片时 total 为 0，不抛异常', () => {
  const result = runProbe(PROBE, { document: makeDocument(), subs: subs('abc'), windowExtras: VIEWPORT });

  assert.deepEqual(result, { ok: false, index: -1, total: 0, reason: 'card_not_found' });
});

test('卡片比容器高且容器已滚动：取卡片与容器可视区的交集中心', () => {
  const box = scroller({ left: 0, top: 100, width: 824, height: 281 });
  box.scrollTop = 300;
  // 卡片在内容里的位置把它顶到了容器可视区的中段；卡片中心 513 已经在容器外。
  const target = card('/explore/abc123', { left: 100, top: 300, width: 400, height: 427 });
  box.append(target);
  const document = makeDocument([box]);

  const result = runProbe(PROBE, { document, subs: subs('abc123'), windowExtras: VIEWPORT });

  assert.equal(result.ok, true);
  assert.equal(result.x, 300);
  assert.equal(result.y, 341);
  assert.ok(result.y >= 300 && result.y <= 381, `点击点不在容器交集内: ${result.y}`);
  assert.ok(result.y < 513, '不能退回卡片几何中心');
  assert.equal(document.elementFromPoint(result.x, result.y).closest('section.note-item'), target);
  assert.equal(box.scrollTop, 300, '交集非空时不应该再滚动容器');
});

test('卡片完全在容器可视区外：调整容器 scrollTop 后重新取交集中心', () => {
  const box = scroller({ left: 0, top: 100, width: 824, height: 281 });
  const target = card('/explore/abc123', { left: 100, top: 600, width: 400, height: 427 });
  box.append(target);
  let scrollTop = 0;
  Object.defineProperty(box, 'scrollTop', {
    configurable: true,
    get: () => scrollTop,
    set: value => {
      const delta = value - scrollTop;
      scrollTop = value;
      target._rect.top -= delta;
    },
  });
  const document = makeDocument([box]);

  const result = runProbe(PROBE, { document, subs: subs('abc123'), windowExtras: VIEWPORT });

  assert.equal(result.ok, true);
  assert.equal(box.scrollTop, 492, '卡片顶部应对齐到容器可视区顶部 + 8px');
  assert.equal(result.x, 300);
  assert.equal(result.y, 245);
  assert.ok(result.y >= 108 && result.y <= 381, `点击点不在调整后的交集内: ${result.y}`);
  assert.equal(document.elementFromPoint(result.x, result.y).closest('section.note-item'), target);
});

test('吸顶栏盖住卡片上半部分：选点必须落在卡片上而不是 header', () => {
  const target = card('/explore/abc123', { left: 100, top: 50, width: 200, height: 500 });
  const sticky = el('div', {
    className: 'search-layout__top',
    rect: { left: 0, top: 0, width: 824, height: 300 },
  });
  // header 排在卡片之后，模拟它盖在卡片上层
  const document = makeDocument([target, sticky]);

  const result = runProbe(PROBE, {
    document,
    subs: subs('abc123'),
    windowExtras: {
      ...VIEWPORT,
      getComputedStyle: node => ({ position: node === sticky ? 'fixed' : 'static' }),
    },
  });

  assert.equal(result.ok, true);
  assert.ok(result.y >= 300, `选点落在吸顶栏下沿之上: ${result.y}`);
  const hit = document.elementFromPoint(result.x, result.y);
  assert.equal(hit.closest('section.note-item'), target);
});

test('卡片被吸顶栏完全盖住：返回 point_blocked，不盲点', () => {
  const target = card('/explore/abc123', { left: 100, top: 50, width: 200, height: 100 });
  const sticky = el('div', {
    className: 'search-layout__top',
    rect: { left: 0, top: 0, width: 824, height: 400 },
  });
  const document = makeDocument([target, sticky]);

  const result = runProbe(PROBE, {
    document,
    subs: subs('abc123'),
    windowExtras: {
      ...VIEWPORT,
      getComputedStyle: node => ({ position: node === sticky ? 'fixed' : 'static' }),
    },
  });

  assert.deepEqual(result, { ok: false, index: 0, total: 1, reason: 'point_blocked' });
});

test('中心被浮层遮住：换一个落在卡片上的候选点', () => {
  const target = card('/explore/abc123', { left: 100, top: 100, width: 400, height: 400 });
  const mask = el('div', {
    className: 'floating-mask',
    rect: { left: 250, top: 250, width: 100, height: 100 },
  });
  const document = makeDocument([target, mask]);

  const result = runProbe(PROBE, { document, subs: subs('abc123'), windowExtras: VIEWPORT });

  assert.equal(result.ok, true);
  assert.equal(document.elementFromPoint(result.x, result.y).closest('section.note-item'), target);
});

test('结构变了：querySelectorAll 抛异常时返回 ok:false 而不是抛', () => {
  const document = makeDocument();
  document.querySelectorAll = () => { throw new Error('boom'); };

  const result = runProbe(PROBE, { document, subs: subs('abc'), windowExtras: VIEWPORT });

  assert.equal(result.ok, false);
  assert.equal(result.index, -1);
  assert.match(result.reason, /boom/);
});
