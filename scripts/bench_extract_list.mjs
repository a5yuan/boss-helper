/* extract_list.js 前后对比基准。

在 headless Chrome 里造一个约 15000 元素的合成列表页，交替执行「改前」
（git 里的旧版）和「改后」（工作区版本）两个脚本，计时全部发生在页面内，
不把 CDP 往返算进脚本耗时。另外单独测一次纯 CDP 往返作参照。

用法：
  node scripts/bench_extract_list.mjs --before-ref 7b9e94b
  node scripts/bench_extract_list.mjs --before-ref 7b9e94b --samples 31
  node scripts/bench_extract_list.mjs --before-ref HEAD~2 --chrome "C:/.../chrome.exe"
*/
import { execFileSync, spawn } from 'node:child_process';
import fs from 'node:fs';
import net from 'node:net';
import os from 'node:os';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');

function arg(name, fallback) {
  const hit = process.argv.find(a => a.startsWith(`--${name}=`));
  return hit ? hit.slice(name.length + 3) : fallback;
}

const BEFORE_REF = arg('before-ref', 'HEAD~2');
const SAMPLES = Number(arg('samples', '21'));
const ITER = Number(arg('iter', '50'));
const CHROME = arg('chrome', process.env.CHROME_PATH || detectChrome());

function detectChrome() {
  const candidates = [
    `${process.env.ProgramFiles}\\Google\\Chrome\\Application\\chrome.exe`,
    `${process.env['ProgramFiles(x86)']}\\Google\\Chrome\\Application\\chrome.exe`,
    `${process.env.LOCALAPPDATA}\\Google\\Chrome\\Application\\chrome.exe`,
    '/usr/bin/google-chrome',
    '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',
  ].filter(Boolean);
  const found = candidates.find(p => fs.existsSync(p));
  if (!found) {
    throw new Error('没找到 Chrome，用 --chrome=<path> 或 CHROME_PATH 指定');
  }
  return found;
}

function gitShow(ref, file) {
  return execFileSync('git', ['show', `${ref}:${file}`], { cwd: ROOT, encoding: 'utf8' });
}

async function freePort() {
  return new Promise((resolve, reject) => {
    const server = net.createServer();
    server.on('error', reject);
    server.listen(0, '127.0.0.1', () => {
      const { port } = server.address();
      server.close(() => resolve(port));
    });
  });
}

async function waitForCdp(port, deadlineMs = 15000) {
  const deadline = Date.now() + deadlineMs;
  while (Date.now() < deadline) {
    try {
      const res = await fetch(`http://127.0.0.1:${port}/json/list`);
      if (res.ok) {
        const targets = await res.json();
        const page = targets.find(t => t.type === 'page');
        if (page) return page.webSocketDebuggerUrl;
      }
    } catch {
      /* 浏览器还没起来，继续等 */
    }
    await new Promise(r => setTimeout(r, 100));
  }
  throw new Error(`Chrome 在 ${deadlineMs}ms 内没有暴露 CDP`);
}

function connect(url) {
  const ws = new WebSocket(url);
  const pending = new Map();
  let nextId = 1;
  ws.onmessage = event => {
    const msg = JSON.parse(event.data);
    if (!msg.id || !pending.has(msg.id)) return;
    const { resolve, reject } = pending.get(msg.id);
    pending.delete(msg.id);
    if (msg.error) reject(new Error(JSON.stringify(msg.error)));
    else resolve(msg.result);
  };
  const ready = new Promise((resolve, reject) => {
    ws.onopen = resolve;
    ws.onerror = () => reject(new Error('WebSocket 连接失败'));
  });
  return {
    ready,
    send(method, params = {}) {
      const id = nextId++;
      ws.send(JSON.stringify({ id, method, params }));
      return new Promise((resolve, reject) => pending.set(id, { resolve, reject }));
    },
    close() { ws.close(); },
  };
}

function makePageHtml() {
  const filler = n => '<span class="filler">x</span>'.repeat(n);
  const cards = Array.from({ length: 30 }, (_, i) =>
    `<li class="job-card-wrapper"><div class="job-card-box" data-idx="${i}">`
    + `${filler(50)}</div></li>`).join('');
  return '<div id="app"><div class="job-list-box"><ul>'
    + cards
    + `</ul></div><div class="side-panel">${filler(13440)}</div></div>`;
}

function pageSetupExpression(cardCount) {
  return `(() => {
    document.body.innerHTML = ${JSON.stringify(makePageHtml())};
    const boxes = document.querySelectorAll('.job-card-box');
    let uid = 1;
    boxes.forEach((el, i) => {
      el.__vue__ = {
        _uid: uid++,
        $options: { propsData: { data: {
          securityId: 'sid-' + i,
          jobName: '岗位 ' + i,
          salaryDesc: '10-20K',
          areaDistrict: '西湖区',
          brandName: '公司 ' + i,
        } } },
      };
    });
    // 页面别处也有 Vue 实例，但没有岗位字段：旧实现同样会读到它们。
    document.querySelectorAll('.filler').forEach((el, i) => {
      if (i % 500 === 0) {
        el.__vue__ = { _uid: 100000 + i, $options: { propsData: { data: { some: 'x' } } } };
      }
    });
    return { elements: document.querySelectorAll('*').length, boxes: boxes.length };
  })()`;
}

function benchExpression(beforeSrc, afterSrc, samples, iter) {
  return `(() => {
    const before = new Function('return (' + ${JSON.stringify(beforeSrc)} + ');');
    const after = new Function('return (' + ${JSON.stringify(afterSrc)} + ');');
    // 单次调用只有零点几毫秒，页面内 performance.now 精度不够；
    // 每样本连跑 iter 次再除以 iter，把时钟噪声摊薄。
    const batch = (fn) => {
      let raw = '';
      const t0 = performance.now();
      for (let i = 0; i < ${iter}; i++) raw = fn();
      const t1 = performance.now();
      const jobs = JSON.parse(raw);
      if (!jobs.length) throw new Error('脚本没有提取到岗位');
      return { ms: (t1 - t0) / ${iter}, raw };
    };
    for (let i = 0; i < 2; i++) { batch(before); batch(after); }
    const beforeTimes = [];
    const afterTimes = [];
    let beforeRaw = '';
    let afterRaw = '';
    for (let i = 0; i < ${samples}; i++) {
      if (i % 2 === 0) {
        const a = batch(before); beforeTimes.push(a.ms); beforeRaw = a.raw;
        const b = batch(after); afterTimes.push(b.ms); afterRaw = b.raw;
      } else {
        const b = batch(after); afterTimes.push(b.ms); afterRaw = b.raw;
        const a = batch(before); beforeTimes.push(a.ms); beforeRaw = a.raw;
      }
    }
    const stats = (xs) => {
      const sorted = [...xs].sort((p, q) => p - q);
      const mid = Math.floor(sorted.length / 2);
      const median = sorted.length % 2 ? sorted[mid] : (sorted[mid - 1] + sorted[mid]) / 2;
      return { median, min: sorted[0], max: sorted[sorted.length - 1] };
    };
    // 选择器本身的成本：解释「改后」还剩多少时间花在哪
    const selectors = [
      '.job-card-box',
      '.job-card-wrap,.job-card',
      '[class*="job-card"]',
      '.job-card-box,.job-card-wrap,.job-card,[class*="job-card"]',
      '*',
    ];
    const selectorStats = selectors.map(sel => {
      const times = [];
      for (let i = 0; i < 51; i++) {
        const t0 = performance.now();
        document.querySelectorAll(sel);
        times.push(performance.now() - t0);
      }
      return { selector: sel, ...stats(times) };
    });
    return JSON.stringify({
      before: stats(beforeTimes),
      after: stats(afterTimes),
      sameOutput: beforeRaw === afterRaw,
      jobCount: JSON.parse(afterRaw).length,
      selectorStats,
    });
  })()`;
}

const fmt = n => `${n.toFixed(2)} ms`;

async function main() {
  const beforeSrc = gitShow(BEFORE_REF, 'src/js/extract_list.js');
  const afterSrc = fs.readFileSync(path.join(ROOT, 'src', 'js', 'extract_list.js'), 'utf8');
  if (!beforeSrc.includes("querySelectorAll('*')")) {
    throw new Error(`${BEFORE_REF} 里的 extract_list.js 不是旧实现，换一个 --before-ref`);
  }

  const port = await freePort();
  const profile = fs.mkdtempSync(path.join(os.tmpdir(), 'boss-extract-bench-'));
  const chrome = spawn(CHROME, [
    '--headless=new',
    `--remote-debugging-port=${port}`,
    `--user-data-dir=${profile}`,
    '--no-first-run',
    '--no-default-browser-check',
    '--disable-gpu',
    'about:blank',
  ], { stdio: 'ignore' });

  let cdp;
  try {
    const wsUrl = await waitForCdp(port);
    cdp = connect(wsUrl);
    await cdp.ready;
    await cdp.send('Runtime.enable');

    const evaluate = async expression => {
      const res = await cdp.send('Runtime.evaluate', {
        expression,
        returnByValue: true,
        awaitPromise: true,
        timeout: 60000,
      });
      if (res.exceptionDetails) {
        throw new Error(res.exceptionDetails.exception?.description || '页面脚本抛异常');
      }
      return res.result.value;
    };

    const setup = await evaluate(pageSetupExpression(30));
    const result = JSON.parse(await evaluate(benchExpression(beforeSrc, afterSrc, SAMPLES, ITER)));

    const roundTrips = [];
    for (let i = 0; i < 20; i++) {
      const t0 = performance.now();
      await evaluate('1 + 1');
      roundTrips.push(performance.now() - t0);
    }
    roundTrips.sort((a, b) => a - b);
    const roundTripMedian = roundTrips[Math.floor(roundTrips.length / 2)];

    console.log(`Chrome: ${CHROME}`);
    console.log(`旧实现: ${BEFORE_REF}:src/js/extract_list.js`);
    console.log(`测试页: ${setup.elements} 个元素，${setup.boxes} 张岗位卡片`);
    console.log(`每边 ${SAMPLES} 个样本 × ${ITER} 次调用，交替执行，计时在页面内（不含 CDP 往返）`);
    console.log('');
    console.log(`改前  p50 ${fmt(result.before.median)}  (min ${fmt(result.before.min)}, max ${fmt(result.before.max)})`);
    console.log(`改后  p50 ${fmt(result.after.median)}  (min ${fmt(result.after.min)}, max ${fmt(result.after.max)})`);
    console.log(`提速  ${(result.before.median / result.after.median).toFixed(2)}x，少 ${fmt(result.before.median - result.after.median)}`);
    console.log(`返回一致: ${result.sameOutput ? '是' : '否'}（${result.jobCount} 条岗位）`);
    console.log(`纯 CDP 往返 p50: ${fmt(roundTripMedian)}`);
    console.log('');
    console.log('选择器单项 p50（同一页面，各 51 次）:');
    for (const item of result.selectorStats) {
      console.log(`  ${fmt(item.median).padStart(10)}  ${item.selector}`);
    }
    if (!result.sameOutput) process.exitCode = 1;
  } finally {
    if (cdp) cdp.close();
    chrome.kill();
    if (chrome.exitCode === null) {
      await new Promise(resolve => {
        chrome.once('exit', resolve);
        setTimeout(resolve, 3000);
      });
    }
    for (let i = 0; i < 5; i++) {
      try {
        fs.rmSync(profile, { recursive: true, force: true });
        break;
      } catch {
        await new Promise(r => setTimeout(r, 200));
      }
    }
  }
}

main().catch(error => {
  console.error(error);
  process.exit(1);
});
