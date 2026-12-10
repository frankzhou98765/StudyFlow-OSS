// Run on Windows with a release ZIP. All browser interactions use the extracted app.
import assert from 'node:assert/strict';
import {execFileSync, spawn} from 'node:child_process';
import {createServer} from 'node:http';
import {once} from 'node:events';
import {existsSync, mkdtempSync, readFileSync, realpathSync, rmSync, writeFileSync} from 'node:fs';
import {tmpdir} from 'node:os';
import {basename, dirname, join, resolve} from 'node:path';
import {chromium, expect} from '@playwright/test';

const zip = resolve(process.argv[2]);
const directory = mkdtempSync(join(tmpdir(), '知序 release '));
execFileSync('tar.exe', ['-xf', zip, '-C', directory]);
assert.equal(existsSync(join(directory, 'demo-data')), false);
const manifest = JSON.parse(readFileSync(join(directory, 'release-manifest.json'), 'utf8'));
const decoy = join(directory, 'must-stay-absent', 'planner.db');
writeFileSync(join(directory, '.env'), 'LLM_API_KEY_FILE=missing-private-key\n');
const browserReceipt = join(directory, 'browser-url.txt');
// Capture the normal OS browser handoff, then visit that exact address in a clean Edge profile.
writeFileSync(join(directory, 'capture_browser.py'),
  "import sys\nfrom pathlib import Path\nPath('browser-url.txt').write_text(sys.argv[1], encoding='ascii')\n");
let externalProxyAttempts = 0;
const proxy = createServer((_req, res) => { externalProxyAttempts++; res.writeHead(502).end(); });
proxy.on('connect', (_req, socket) => { externalProxyAttempts++; socket.destroy(); });
proxy.listen(0, '127.0.0.1');
await once(proxy, 'listening');
const proxyURL = 'http://127.0.0.1:' + proxy.address().port;
let child;
let origin;
async function start() {
  if (existsSync(browserReceipt)) rmSync(browserReceipt);
  child = spawn(process.env.ComSpec || 'cmd.exe', ['/d', '/c', '启动知序.cmd'], {
    cwd: directory, windowsHide: true, stdio: ['ignore', 'pipe', 'pipe'],
    env: {...process.env, PLANNER_DB: decoy, PLANNER_AUTH_MODE: 'accounts', PLANNER_MODE: 'llm',
      LLM_API_KEY_FILE: 'missing-private-key', HTTP_PROXY: proxyURL, HTTPS_PROXY: proxyURL,
      ALL_PROXY: proxyURL, NO_PROXY: '127.0.0.1,localhost', BROWSER:'runtime/python.exe capture_browser.py %s'},
  });
  origin = await new Promise((resolveURL, reject) => {
    let output = '';
    const timer = setTimeout(() => reject(Error('Demo startup timed out: ' + output.slice(-1800))), 35000);
    function read(chunk) {
      output += chunk.toString();
      const match = output.match(/http:\/\/127\.0\.0\.1:\d+/);
      if (match) { clearTimeout(timer); resolveURL(match[0]); }
    }
    child.stdout.on('data', read);
    child.stderr.on('data', read);
    child.once('error', error => { clearTimeout(timer); reject(error); });
    child.once('exit', code => { clearTimeout(timer); reject(Error('Demo stopped ' + code + ': ' + output.slice(-1800))); });
  });
  await expect.poll(() => existsSync(browserReceipt) ? readFileSync(browserReceipt, 'ascii') : '').toBe(origin);
  const health = await (await fetch(origin + '/api/health')).json();
  assert.equal(health.mode, 'demo');
  assert.equal(health.runtime.source_commit, manifest.commit);
}
async function stop() {
  if (!child || child.exitCode !== null) return;
  const done = once(child, 'exit');
  execFileSync('taskkill.exe', ['/pid', String(child.pid), '/t', '/f'], {windowsHide: true, stdio: 'ignore'});
  await done;
  child = undefined;
}
async function goalState(goal) {
  const r = await fetch(origin + '/api/v1/goals/' + goal + '/state');
  assert.equal(r.status, 200);
  return (await r.json()).data;
}

let browser;
try {
  await start();
  browser = await chromium.launch({channel: 'msedge', headless: true});
  const page = await browser.newPage({viewport: {width: 1440, height: 1000}});
  const external = [];
  await page.route(/^https?:/, route => {
    if (new URL(route.request().url()).origin === origin) return route.continue();
    external.push(new URL(route.request().url()).hostname);
    return route.abort();
  });
  await page.goto(origin);
  await page.getByRole('button', {name: '账户与设置'}).click();
  await page.getByRole('button', {name: '设置', exact: true}).click();
  await page.getByRole('button', {name: '关于知序', exact: true}).click();
  await page.getByText('载入新的 Python 示例', {exact: true}).click();
  const [sampleResponse] = await Promise.all([
    page.waitForResponse(r => new URL(r.url()).pathname === '/api/demo' && r.request().method() === 'POST'),
    page.getByRole('button', {name: '确认载入示例'}).click(),
  ]);
  assert.equal(sampleResponse.status(), 200);
  const sample = await sampleResponse.json();
  assert.equal(sample.goal.is_sample, true);
  await page.waitForURL('**/sets/*/plan');
  const planPath = new URL(page.url()).pathname;
  const closeSettings = page.getByRole('button', {name: '关闭设置', exact: true}).filter({visible:true});
  if (await closeSettings.count()) await closeSettings.first().click();
  const [calendarResponse] = await Promise.all([
    page.waitForResponse(r => new URL(r.url()).pathname === '/api/v1/calendar' && !r.url().includes('events_only')),
    page.getByRole('link', {name: '日历', exact: true}).click(),
  ]);
  await expect(page.getByRole('heading', {name: '学习日历'})).toBeVisible();
  assert.equal(calendarResponse.status(), 200);
  const calendar = (await calendarResponse.json()).data;
  assert.ok(calendar.allocations.some(item => item.goal_id === sample.goal.id));
  await page.goto(origin + planPath);
  await page.getByRole('link', {name: '每日任务', exact: true}).click();
  const pending = page.locator('[data-daily-task]').filter({has:page.getByRole('checkbox', {checked:false})}).first();
  await expect(pending).toBeVisible();
  const task = await pending.getAttribute('data-daily-task');
  const [completed] = await Promise.all([
    page.waitForResponse(r => r.request().method() === 'POST' && /\/(completion|checkins)(\?|$)/.test(r.url())),
    pending.getByRole('checkbox').check(),
  ]);
  assert.equal(completed.status(), 200);
  const before = await goalState(sample.goal.id);
  assert.equal(before.tasks.find(t => t.id === task).status, 'done');
  const dailyPath = new URL(page.url()).pathname + new URL(page.url()).search;
  await page.goto('about:blank');
  await stop();
  await start();
  await page.goto(origin + dailyPath);
  await expect(page.locator('[data-daily-task="' + task + '"]').getByRole('checkbox')).toBeChecked();
  const after = await goalState(sample.goal.id);
  assert.deepEqual(after.checkins, before.checkins);
  assert.equal(existsSync(decoy), false);
  assert.deepEqual(external, []);
  assert.equal(externalProxyAttempts, 0);
  const countScript = [
    'from pathlib import Path', 'import sqlite3',
    "p=Path('demo-data/planner.db.usage.db')",
    "print(sqlite3.connect(p.resolve().as_uri()+'?mode=ro', uri=True).execute('SELECT COUNT(*) FROM requests').fetchone()[0] if p.is_file() else 0)",
  ].join('\n');
  assert.equal(execFileSync(join(directory, 'runtime/python.exe'), ['-c', countScript], {cwd:directory,encoding:'utf8'}).trim(), '0');
  console.log(JSON.stringify({sampleLoaded:true, calendar:true, checkin:true, restartPersisted:true,
    modelRequests:0, externalBrowserRequests:external.length, externalProxyAttempts, source:manifest.commit}));
} finally {
  if (browser) await browser.close();
  try { await stop(); } finally { proxy.close(); }
  const target = realpathSync(directory);
  if (dirname(target) === realpathSync(tmpdir()) && basename(target).startsWith('知序 release ')) {
    rmSync(target, {recursive:true, maxRetries:3});
  }
}
