import test from 'node:test';
import assert from 'node:assert/strict';
import { el, makeDocument } from './dom.mjs';
import { runProbe } from './run.mjs';

const PROBE = 'xhs_click.js';
const subs = id => ({ '__NOTE_ID__': JSON.stringify(id) });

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

  const result = runProbe(PROBE, { document, subs: subs('def456') });

  assert.deepEqual(result, { ok: true, index: 1, total: 2, x: 60, y: 20 });
  assert.equal(second.scrolledIntoView, 1);
  assert.equal(second.lastScrollOptions.block, 'center');
  assert.equal(first.scrolledIntoView, 0);
});

test('href 带 query 时仍能匹配 note id', () => {
  const document = makeDocument([card('/explore/xyz?xsec_token=t', { width: 40, height: 20 })]);

  const result = runProbe(PROBE, { document, subs: subs('xyz') });

  assert.equal(result.ok, true);
  assert.equal(result.index, 0);
});

test('精确匹配：href 里的 note id 更长时不能点错卡片', () => {
  const document = makeDocument([
    card('/explore/abc1234', { width: 40, height: 20 }),
    card('/explore/def456', { width: 40, height: 20 }),
  ]);

  const result = runProbe(PROBE, { document, subs: subs('abc123') });

  assert.deepEqual(result, { ok: false, index: -1, total: 2, reason: 'card_not_found' });
});

test('缺卡片：找不到 note id 时返回 ok:false / card_not_found', () => {
  const document = makeDocument([card('/explore/abc123')]);

  const result = runProbe(PROBE, { document, subs: subs('NOPE') });

  assert.deepEqual(result, { ok: false, index: -1, total: 1, reason: 'card_not_found' });
});

test('空列表：没有卡片时 total 为 0，不抛异常', () => {
  const result = runProbe(PROBE, { document: makeDocument(), subs: subs('abc') });

  assert.deepEqual(result, { ok: false, index: -1, total: 0, reason: 'card_not_found' });
});

test('结构变了：querySelectorAll 抛异常时返回 ok:false 而不是抛', () => {
  const document = makeDocument();
  document.querySelectorAll = () => { throw new Error('boom'); };

  const result = runProbe(PROBE, { document, subs: subs('abc') });

  assert.equal(result.ok, false);
  assert.equal(result.index, -1);
  assert.match(result.reason, /boom/);
});
