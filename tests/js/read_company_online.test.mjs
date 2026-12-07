import test from 'node:test';
import assert from 'node:assert/strict';
import { el, makeDocument } from './dom.mjs';
import { runProbe } from './run.mjs';

const PROBE = 'read_company_online.js';
const EVIDENCE_KEYS = ['card_sel', 'row_sel', 'logo', 'logo_cls',
  'span_scope', 'row_text_len', 'vue'];

function vm(data) {
  return { $options: { propsData: { data } } };
}

// 构造一张卡片：Vue 数据挂在卡片本身，公司行里放 logo，按需放在线图标。
function card(securityId, {
  text = '招聘者',
  onlineIcon = false,
  vueOnline,
  className = 'job-card-box',
} = {}) {
  const box = el('div', { className });
  box.__vue__ = vm({ securityId, bossOnline: vueOnline });
  const row = el('a', { className: 'boss-info', text });
  const logo = el('div', { className: 'boss-logo' });
  if (onlineIcon) logo.append(el('i', { className: 'boss-online-icon' }));
  row.append(logo);
  box.append(row);
  return box;
}

function run(document, sids) {
  return runProbe(PROBE, { document, subs: { '__SIDS__': JSON.stringify(sids) } });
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

test('一次调用覆盖多张卡片：在线 / 离线 / 行空 / Vue 兜底 / 缺卡', () => {
  const document = makeDocument([
    card('s-online', { text: '招聘者 在线', onlineIcon: true }),
    card('s-offline', { text: '招聘者 王女士' }),
    card('s-empty', { text: '' }),
    card('s-vue', { text: '', vueOnline: true }),
  ]);

  const result = run(document, ['s-online', 's-offline', 's-empty', 's-vue', 's-absent']);

  assert.equal(result.ok, true);
  assert.deepEqual(Object.keys(result.probes),
    ['s-online', 's-offline', 's-empty', 's-vue', 's-absent']);

  assert.equal(result.probes['s-online'].ok, true);
  assert.equal(result.probes['s-online'].online, true);
  assert.equal(result.probes['s-online'].source, 'dom');
  assert.equal(result.probes['s-online'].evidence.span_scope, 'logo');

  assert.equal(result.probes['s-offline'].ok, true);
  assert.equal(result.probes['s-offline'].online, false);
  assert.equal(result.probes['s-offline'].source, 'dom');
  assert.ok(result.probes['s-offline'].evidence.row_text_len > 0);

  assert.equal(result.probes['s-empty'].ok, false);
  assert.equal(result.probes['s-empty'].reason, 'row_empty');
  assert.equal(result.probes['s-empty'].evidence.row_text_len, 0);

  assert.equal(result.probes['s-vue'].ok, true);
  assert.equal(result.probes['s-vue'].online, true);
  assert.equal(result.probes['s-vue'].source, 'vue');
  assert.equal(result.probes['s-vue'].evidence.vue, true);

  assert.deepEqual(result.probes['s-absent'], {
    ok: false,
    reason: 'card_not_found',
    evidence: {
      card_sel: '', row_sel: '', logo: false, logo_cls: '',
      span_scope: 'none', row_text_len: 0, vue: null,
    },
  });
});

test('证据键顺序固定', () => {
  const document = makeDocument([card('s1', { onlineIcon: true })]);

  const result = run(document, ['s1']);

  assert.deepEqual(Object.keys(result.probes.s1.evidence), EVIDENCE_KEYS);
});

test('一次探针调用覆盖多张卡片，主路径不扫全页', () => {
  const document = makeDocument([
    card('s1', { onlineIcon: true }),
    card('s2', { text: '招聘者' }),
    card('s3', { text: '', vueOnline: false }),
  ]);
  const calls = countQueries(document);

  const result = run(document, ['s1', 's2', 's3']);

  assert.deepEqual(Object.keys(result.probes), ['s1', 's2', 's3']);
  assert.deepEqual(calls.filter(selector => selector === '*'), []);
});

test('定向扫描记录 job-card-wrap 类名', () => {
  const document = makeDocument([
    card('w1', { className: 'job-card-wrap' }),
    card('c1', { className: 'job-card' }),
  ]);

  const result = run(document, ['w1', 'c1']);

  assert.equal(result.probes.w1.evidence.card_sel, '.job-card-wrap');
  assert.equal(result.probes.c1.evidence.card_sel, '.job-card');
});

test('两层定向都没命中时走有上限的全页扫描', () => {
  const shell = el('div', { className: 'list-shell' });
  const deep = el('span');
  deep.__vue__ = vm({ securityId: 'deep' });
  shell.append(deep);
  const document = makeDocument([shell]);

  const result = run(document, ['deep']);

  assert.equal(result.probes.deep.ok, false);
  assert.equal(result.probes.deep.reason, 'logo_missing');
  assert.equal(result.probes.deep.evidence.card_sel, 'full_scan');
});
