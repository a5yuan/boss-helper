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

test('正常：按 note id 找到卡片，返回圆整后的中心坐标', () => {
  const first = card('/explore/abc123', { left: 100, top: 50, width: 200, height: 40 });
  const second = card('/explore/def456', { left: 10, top: 10, width: 100, height: 20 });
  const document = makeDocument([first, second]);

  const result = runProbe(PROBE, { document, subs: subs('def456'), windowExtras: VIEWPORT });

  assert.deepEqual(result, { ok: true, index: 1, total: 2, x: 60, y: 20 });
  // 卡片已经完整可见，不应该再滚动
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

test('不在可视区：先滚动，滚动后重新取 rect 再选点', () => {
  const target = card('/explore/abc123', { left: 100, top: 900, width: 200, height: 100 });
  target.scrollIntoView = () => {
    target.scrolledIntoView += 1;
    target._rect = { left: 100, top: 300, width: 200, height: 100 };
  };
  const document = makeDocument([target]);

  const result = runProbe(PROBE, { document, subs: subs('abc123'), windowExtras: VIEWPORT });

  assert.equal(target.scrolledIntoView, 1);
  assert.deepEqual(result, { ok: true, index: 0, total: 1, x: 200, y: 350 });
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
