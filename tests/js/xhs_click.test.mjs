import test from 'node:test';
import assert from 'node:assert/strict';
import { el, makeDocument } from './dom.mjs';
import { runProbe } from './run.mjs';

const PROBE = 'xhs_click.js';
const subs = id => ({ '__NOTE_ID__': JSON.stringify(id) });
const RECT = { left: 0, top: 0, width: 100, height: 100 };

function noteCard(children, rect = RECT) {
  return el('section', { className: 'note-item', rect, children });
}

test('主路径：对 a.cover 派发 mousedown / mouseup / click，bubbles=true', () => {
  const cover = el('a', {
    className: 'cover',
    attrs: { href: '/explore/abc123' },
    rect: { left: 10, top: 20, width: 100, height: 40 },
  });
  const document = makeDocument([noteCard([cover])]);

  const result = runProbe(PROBE, { document, subs: subs('abc123') });

  assert.equal(result.ok, true);
  assert.equal(result.index, 0);
  assert.equal(result.total, 1);
  assert.equal(result.cover, 'a.cover');
  assert.deepEqual(result.dispatched, ['mousedown', 'mouseup', 'click']);
  assert.deepEqual(cover.dispatched.map(e => e.type), ['mousedown', 'mouseup', 'click']);
  assert.ok(cover.dispatched.every(e => e.bubbles === true));
  assert.ok(cover.dispatched.every(e => e.cancelable === true));
  assert.ok(cover.dispatched.every(e => e.button === 0));
  assert.ok(cover.dispatched.every(e => e.clientX === 60 && e.clientY === 40));
  assert.equal(result.x, 60);
  assert.equal(result.y, 40);
});

test('封面回退：没有 a.cover 时派发到卡片里的 a', () => {
  const link = el('a', {
    attrs: { href: '/explore/abc123' },
    rect: { left: 0, top: 0, width: 40, height: 20 },
  });
  const document = makeDocument([noteCard([link])]);

  const result = runProbe(PROBE, { document, subs: subs('abc123') });

  assert.equal(result.ok, true);
  assert.equal(result.cover, 'a');
  assert.equal(link.dispatched.length, 3);
});

test('封面回退：没有 a 时派发到 section 本身', () => {
  const link = el('a', { attrs: { href: '/explore/abc123' } });
  const card = noteCard([link]);
  // 模拟封面查询失败：id 仍能从 querySelectorAll 找到，但 querySelector('a') 返回 null。
  const originalQuery = card.querySelector.bind(card);
  card.querySelector = selector => (selector === 'a' ? null : originalQuery(selector));
  const document = makeDocument([card]);

  const result = runProbe(PROBE, { document, subs: subs('abc123') });

  assert.equal(result.ok, true);
  assert.equal(result.cover, 'section');
  assert.equal(card.dispatched.length, 3);
  assert.equal(link.dispatched.length, 0);
});

test('href 带 query 时仍能匹配 note id', () => {
  const link = el('a', { attrs: { href: '/explore/xyz?xsec_token=t' } });
  const document = makeDocument([noteCard([link])]);

  const result = runProbe(PROBE, { document, subs: subs('xyz') });

  assert.equal(result.ok, true);
  assert.equal(result.index, 0);
});

test('精确匹配：href 里的 note id 更长时不能点错卡片', () => {
  const document = makeDocument([
    noteCard([el('a', { attrs: { href: '/explore/abc1234' } })]),
    noteCard([el('a', { attrs: { href: '/explore/def456' } })]),
  ]);

  const result = runProbe(PROBE, { document, subs: subs('abc123') });

  assert.deepEqual(result, { ok: false, index: -1, total: 2, reason: 'card_not_found' });
});

test('缺卡片：找不到 note id 时返回 ok:false / card_not_found', () => {
  const document = makeDocument([noteCard([el('a', { attrs: { href: '/explore/abc123' } })])]);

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
