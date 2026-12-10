// Builds the promo video and its still from scripts/promo.html:
//   node scripts/build_promo.mjs                  how-america-votes-promo-2026.mp4 (750 frames, 25 seconds) and
//                                                 how-america-votes-promo-2026.png, both in the repo root
//   node scripts/build_promo.mjs 0 120 still      only those frames, as PNGs in a folder it names, to look at
//   node scripts/build_promo.mjs --dir <folder> … put the frames in that folder
// It serves the repo root on a spare port, loads the page once in headless Chrome or Edge, calls the page's draw(f) for
// each frame and screenshots it at 1080x1350, then joins the frames with ffmpeg. Needs Node 22 or later (for its built-in
// WebSocket), ffmpeg on the PATH for the video, and a connection (the page loads three.js, d3-geo and the shapes from a CDN).
// The video and the still are share images: they stay out of the repository, like the other how-america-votes-*.png files.
import { spawn, spawnSync } from 'node:child_process';
import { createServer } from 'node:http';
import { createReadStream, existsSync, mkdirSync, mkdtempSync, rmSync, statSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { dirname, extname, join, normalize, resolve, sep } from 'node:path';
import { fileURLToPath } from 'node:url';

const ROOT = resolve(dirname(fileURLToPath(import.meta.url)), '..');
const W = 1080, H = 1350;
const OUT = join(ROOT, 'how-america-votes-promo-2026.mp4'), STILL = join(ROOT, 'how-america-votes-promo-2026.png');
const BROWSERS = ['C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe', 'C:\\Program Files (x86)\\Microsoft\\Edge\\Application\\msedge.exe',
  '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome', '/usr/bin/google-chrome', '/usr/bin/chromium'];
const exe = BROWSERS.find(existsSync);
if (!exe) { console.error('No Chrome or Edge found: add its path to BROWSERS.'); process.exit(1); }

const args = process.argv.slice(2);
const dirAt = args.indexOf('--dir'), askedDir = dirAt >= 0 ? resolve(args.splice(dirAt, 2)[1]) : null;
const only = args; // frame numbers, or "still"

// the repo root over HTTP, for the page's modules and data
const TYPES = { '.html': 'text/html; charset=utf-8', '.js': 'text/javascript', '.mjs': 'text/javascript', '.json': 'application/json',
  '.css': 'text/css', '.gz': 'application/gzip', '.png': 'image/png' };
const server = createServer((req, res) => {
  const file = normalize(join(ROOT, decodeURIComponent(new URL(req.url, 'http://x').pathname)));
  if (!file.startsWith(ROOT + sep) || !existsSync(file) || !statSync(file).isFile()) { res.writeHead(404).end(); return; }
  res.writeHead(200, { 'Content-Type': TYPES[extname(file)] ?? 'application/octet-stream', 'Cache-Control': 'no-store' });
  createReadStream(file).pipe(res);
});
await new Promise(done => server.listen(0, '127.0.0.1', done));
const url = `http://127.0.0.1:${server.address().port}/scripts/promo.html`;

const profile = mkdtempSync(join(tmpdir(), 'promo-profile-')); // its own profile, so a browser that's already open isn't handed the job
const chrome = spawn(exe, ['--headless=new', '--hide-scrollbars', '--remote-debugging-port=0', `--user-data-dir=${profile}`,
  '--enable-unsafe-swiftshader', `--window-size=${W},${H}`, 'about:blank'], { stdio: ['ignore', 'ignore', 'pipe'] });
const sleep = ms => new Promise(r => setTimeout(r, ms));
const frames = askedDir ?? mkdtempSync(join(tmpdir(), 'promo-frames-'));
mkdirSync(frames, { recursive: true });
let failed = null;
try {
  const browserWs = await new Promise((done, fail) => { // the browser prints the address to talk to it on
    let err = '';
    chrome.stderr.on('data', d => { err += d; const m = err.match(/DevTools listening on (ws:\/\/\S+)/); if (m) done(m[1]); });
    chrome.on('exit', () => fail(new Error('the browser closed before it was ready')));
    setTimeout(() => fail(new Error('the browser did not start in 30 seconds')), 30000);
  });
  const port = new URL(browserWs).port;
  const page = (await (await fetch(`http://127.0.0.1:${port}/json/list`)).json()).find(t => t.type === 'page');
  const ws = new WebSocket(page.webSocketDebuggerUrl);
  await new Promise((done, fail) => { ws.onopen = done; ws.onerror = () => fail(new Error('could not reach the page')); });
  let next = 0;
  const waiting = new Map(), problems = [];
  ws.onmessage = e => {
    const m = JSON.parse(e.data);
    if (m.method === 'Runtime.exceptionThrown') problems.push(m.params.exceptionDetails.exception?.description ?? m.params.exceptionDetails.text);
    if (waiting.has(m.id)) { waiting.get(m.id)(m); waiting.delete(m.id); }
  };
  const send = (method, params = {}) => new Promise((done, fail) => {
    const id = ++next;
    waiting.set(id, m => m.error ? fail(new Error(`${method}: ${m.error.message}`)) : done(m.result));
    ws.send(JSON.stringify({ id, method, params }));
  });
  const run = async expression => {
    const r = await send('Runtime.evaluate', { expression, awaitPromise: true, returnByValue: true });
    if (r.exceptionDetails) throw new Error(r.exceptionDetails.exception?.description ?? r.exceptionDetails.text);
    return r.result.value;
  };
  await send('Page.enable'); await send('Runtime.enable');
  await send('Emulation.setDeviceMetricsOverride', { width: W, height: H, deviceScaleFactor: 1, mobile: false });
  await send('Page.navigate', { url: `${url}?f=0` });
  let ready = false;
  for (let i = 0; i < 1800 && !ready; i++) { // the page marks itself once its data is loaded and a frame is drawn
    await sleep(100);
    if (problems.length) throw new Error(`the page failed: ${problems[0]}`);
    ready = await run(`document.body.classList.contains('ready')`);
  }
  if (!ready) throw new Error('the page was not ready in 3 minutes');
  const total = await run('FRAMES'), fps = await run('FPS');
  const shot = async (f, file) => {
    await run(`draw(${JSON.stringify(f)})`);
    writeFileSync(file, Buffer.from((await send('Page.captureScreenshot', { format: 'png' })).data, 'base64'));
  };
  const name = f => join(frames, f === 'still' ? 'still.png' : String(f).padStart(4, '0') + '.png');
  if (only.length) {
    for (const f of only) await shot(f === 'still' ? 'still' : +f, name(f === 'still' ? 'still' : +f));
    console.log(`${only.length} frames are in ${frames}`);
  } else {
    const began = Date.now();
    for (let f = 0; f < total; f++) {
      await shot(f, name(f));
      if (f % 50 === 49) console.log(`${f + 1} of ${total} frames, ${Math.round((Date.now() - began) / 1000)} s`);
    }
    await shot('still', STILL);
    console.log(`wrote ${STILL}`);
    // Full-range RGB to the limited-range BT.709 that players expect, so the colors match the page
    const ff = spawnSync('ffmpeg', ['-y', '-loglevel', 'error', '-framerate', String(fps), '-i', join(frames, '%04d.png'),
      '-vf', 'scale=in_range=full:out_range=tv:out_color_matrix=bt709,format=yuv420p', '-c:v', 'libx264', '-preset', 'slow', '-crf', '17',
      '-colorspace', 'bt709', '-color_primaries', 'bt709', '-color_trc', 'bt709', '-movflags', '+faststart', OUT], { stdio: 'inherit' });
    if (ff.status !== 0) throw new Error(`ffmpeg failed; the frames are in ${frames}`);
    console.log(`wrote ${OUT} (${(statSync(OUT).size / 1e6).toFixed(1)} MB, ${total} frames at ${fps} a second)`);
    if (!askedDir) rmSync(frames, { recursive: true, force: true });
  }
  ws.close();
} catch (e) {
  failed = e;
} finally {
  chrome.kill(); server.close();
  await sleep(300);
  try { rmSync(profile, { recursive: true, force: true }); } catch {}
}
if (failed) { console.error(failed.message); process.exit(1); }
