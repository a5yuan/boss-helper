import test from 'node:test';
import assert from 'node:assert/strict';
import { el, makeDocument } from './dom.mjs';
import { runProbe } from './run.mjs';

const PROBE = 'xhs_list.js';

function card({ href = '/explore/n1', title = '笔记标题', author = '作者', text = '' } = {}) {
  const children = [];
  if (href !== null) {
    children.push(el('a', { className: 'title', attrs: { href }, text: title }));
  }
  if (author !== null) {
    children.push(el('div', {
      className: 'author',
      children: [el('span', { className: 'name', text: author })],
    }));
  }
  return el('section', { className: 'note-item', text, children });
}

function track(cardNodes, document) {
  const documentCalls = [];
  const originalDocument = document.querySelectorAll;
  document.querySelectorAll = selector => {
    documentCalls.push(selector);
    return originalDocument.call(document, selector);
  };
  const cardCalls = [];
  for (const node of cardNodes) {
    const original = node.querySelectorAll.bind(node);
    node.querySelectorAll = selector => {
      cardCalls.push(selector);
      return original(selector);
    };
  }
  return { documentCalls, cardCalls };
}

test('选择器锁定：扫描 section.note-item，卡片内找 a[href*="/explore/"]', () => {
  const cards = [card({ href: '/explore/abc123' }), card({ href: '/explore/def456' })];
  const document = makeDocument(cards);
  const calls = track(cards, document);

  const result = runProbe(PROBE, { document });

  assert.ok(calls.documentCalls.includes('section.note-item'));
  assert.ok(calls.cardCalls.includes('a[href*="/explore/"]'));
  assert.equal(result.total, 2);
});

test('正常：解析 href / 标题 / 作者 / 内文 / 序号', () => {
  const document = makeDocument([
    card({ href: '/explore/abc123', title: 'AI 招聘', author: '小明', text: '正文摘要' }),
  ]);

  const result = runProbe(PROBE, { document });

  assert.deepEqual(result, {
    ok: true,
    items: [{
      href: '/explore/abc123',
      title: 'AI 招聘',
      author: '小明',
      text: result.items[0].text,
      index: 0,
    }],
    total: 1,
  });
  assert.ok(result.items[0].text.startsWith('正文摘要'));
});

test('缺 href：卡片没有 a[href*="/explore/"] 时 href 为空串，不抛异常', () => {
  const document = makeDocument([card({ href: null, title: '无链接', author: '作者' })]);

  const result = runProbe(PROBE, { document });

  assert.equal(result.ok, true);
  assert.equal(result.items[0].href, '');
  assert.equal(result.items[0].title, '');
  assert.equal(result.items[0].author, '作者');
});

test('回退：标题读 a.title，缺失时读 .title；作者读 .author .name 的回退', () => {
  const plainTitle = el('div', { className: 'title', text: '普通标题' });
  const wrapperAuthor = el('div', {
    className: 'author-wrapper',
    children: [el('span', { className: 'name', text: '回退作者' })],
  });
  const document = makeDocument([
    el('section', {
      className: 'note-item',
      children: [
        el('a', { attrs: { href: '/explore/x1' } }),
        plainTitle,
        wrapperAuthor,
      ],
    }),
  ]);

  const result = runProbe(PROBE, { document });

  assert.equal(result.items[0].title, '普通标题');
  assert.equal(result.items[0].author, '回退作者');
});

test('结构变了：document.querySelectorAll 抛异常时返回 ok:false 而不是抛', () => {
  const document = makeDocument();
  document.querySelectorAll = () => { throw new Error('boom'); };

  const result = runProbe(PROBE, { document });

  assert.deepEqual(result, { ok: false, items: [], total: 0, reason: 'Error: boom' });
});
