import test from 'node:test';
import assert from 'node:assert/strict';
import { el, makeDocument } from './dom.mjs';
import { runProbe } from './run.mjs';

const PROBE = 'extract_list.js';

let uid = 0;

function vm(data) {
  return { _uid: ++uid, $options: { propsData: { data } } };
}

function job(securityId, over = {}) {
  return {
    securityId,
    jobName: `岗位-${securityId}`,
    salaryDesc: '10-20K',
    areaDistrict: '西湖区',
    brandName: `公司-${securityId}`,
    ...over,
  };
}

function cardNode(data) {
  const box = el('div', { className: 'job-card-box' });
  box.__vue__ = vm(data);
  return box;
}

function countQueries(document) {
  const calls = [];
  const original = document.querySelectorAll;
  document.querySelectorAll = selector => {
    calls.push(selector);
    return original.call(document, selector);
  };
  return calls;
}

test('定向选择器：读取卡片上的 Vue 实例并保持字段原样', () => {
  const document = makeDocument([
    el('div', { className: 'search-filter' }),
    cardNode(job('s1')),
    cardNode(job('s2', { salaryDesc: '', areaDistrict: '', brandName: '' })),
  ]);

  const result = runProbe(PROBE, { document });

  assert.deepEqual(result, [
    {
      securityId: 's1',
      jobName: '岗位-s1',
      salaryDesc: '10-20K',
      areaDistrict: '西湖区',
      brandName: '公司-s1',
    },
    {
      securityId: 's2',
      jobName: '岗位-s2',
      salaryDesc: '',
      areaDistrict: '',
      brandName: '',
    },
  ]);
});

test('定向选择器：Vue 实例挂在卡片父节点时也能取到', () => {
  const host = el('li', { className: 'job-card-host' });
  host.__vue__ = vm(job('p1'));
  host.append(el('div', { className: 'job-card-box' }));

  const result = runProbe(PROBE, { document: makeDocument([host]) });

  assert.equal(result.length, 1);
  assert.equal(result[0].securityId, 'p1');
});

test('定向选择器：卡片类名是 job-card-wrap 时也能取到', () => {
  const card = el('div', { className: 'job-card-wrap' });
  card.__vue__ = vm(job('w1'));

  const result = runProbe(PROBE, { document: makeDocument([card]) });

  assert.equal(result.length, 1);
  assert.equal(result[0].securityId, 'w1');
});

test('定向选择器：非标准卡片类名走 class*=job-card 兜底层', () => {
  const card = el('div', { className: 'job-card-new-style' });
  card.__vue__ = vm(job('x1'));

  const result = runProbe(PROBE, { document: makeDocument([card]) });

  assert.equal(result.length, 1);
  assert.equal(result[0].securityId, 'x1');
});

test('去重：同一 Vue 实例出现在多个卡片元素上时只输出一次', () => {
  const shared = vm(job('dup'));
  const first = el('div', { className: 'job-card-box' });
  const second = el('div', { className: 'job-card-wrap' });
  first.__vue__ = shared;
  second.__vue__ = shared;

  const result = runProbe(PROBE, { document: makeDocument([first, second]) });

  assert.equal(result.length, 1);
  assert.equal(result[0].securityId, 'dup');
});

test('上限：超过 300 条时只输出前 300 条', () => {
  const cards = Array.from({ length: 305 }, (_, i) => cardNode(job(`s${i}`)));

  const result = runProbe(PROBE, { document: makeDocument(cards) });

  assert.equal(result.length, 300);
  assert.equal(result[0].securityId, 's0');
  assert.equal(result[299].securityId, 's299');
});

test('回退：页面没有卡片 class 时仍能全量扫描取到岗位', () => {
  const holder = el('div', { className: 'list-shell' });
  const item = el('span');
  item.__vue__ = vm(job('f1'));
  holder.append(item);
  const document = makeDocument([holder]);
  const calls = countQueries(document);

  const result = runProbe(PROBE, { document });

  assert.equal(result.length, 1);
  assert.equal(result[0].securityId, 'f1');
  assert.ok(calls.includes('*'), '回退路径必须调用 querySelectorAll("*")');
});

test('护栏：3 张卡里只有 2 张的 Vue 在预期位置时，全量扫描补齐第 3 条', () => {
  const first = cardNode(job('g1'));
  const second = cardNode(job('g2'));
  const third = el('div', { className: 'job-card-box' });
  const deep = el('span');
  deep.__vue__ = vm(job('g3'));
  third.append(deep);
  const document = makeDocument([first, second, third]);
  const calls = countQueries(document);

  const result = runProbe(PROBE, { document });

  assert.deepEqual(result.map(item => item.securityId), ['g1', 'g2', 'g3']);
  assert.ok(calls.includes('*'), '岗位数少于命中卡片数时必须全量补齐');
});

test('主路径不做全量扫描：有卡片时不调用 querySelectorAll("*")', () => {
  const document = makeDocument([cardNode(job('s1')), cardNode(job('s2'))]);
  const calls = countQueries(document);

  const result = runProbe(PROBE, { document });

  assert.equal(result.length, 2);
  assert.deepEqual(calls.filter(selector => selector === '*'), []);
});
