#!/usr/bin/env node
// Generative NAEP launcher: sets up the Python side on first run, then starts the models and the app.
//
//   generative-naep              set up if needed, start Von, d1-omni and the app, open the browser
//   generative-naep --no-d1      skip d1-omni (Von alone is enough)
//   generative-naep --no-rows    skip d1-2B, which reads the wording checks (without it the app uses d1-omni's questions)
//   generative-naep --no-learner tools shown the same way for everyone (no literacy-matched parts)
//   generative-naep --setup      set up only, start nothing
//   generative-naep --port 9000  the app's port (default 8765, or the next free one)
//   generative-naep --no-open    don't open the browser
//   generative-naep --host 0.0.0.0  let other computers reach the app (default: this computer only)
//
// The app is Python; this script only installs and starts it, so the same code runs from an npm install and from a
// checkout (start.sh and `npm start` call it). Python environments live in ~/.naep-jev, not in this folder, because a
// virtual environment only works on the machine that built it. In an installed package the NAEP cache and the session
// log go there too, since the package folder may be read-only. Ctrl-C stops everything this script started.
'use strict';
const { spawn, spawnSync } = require('child_process');
const crypto = require('crypto');
const fs = require('fs');
const http = require('http');
const net = require('net');
const os = require('os');
const path = require('path');

const ROOT = path.resolve(__dirname, '..');
const PKG = require(path.join(ROOT, 'package.json'));
const WIN = process.platform === 'win32';
const APPLE_SILICON = process.platform === 'darwin' && process.arch === 'arm64';
const CHECKOUT = fs.existsSync(path.join(ROOT, '.git'));  // a git checkout, not an installed package
const HOME = process.env.NAEP_HOME || path.join(os.homedir(), '.naep-jev');
const PY_DEPS = ['von-sdk>=1.3.7', 'torchvision', 'pillow', 'soundfile', 'setfit'];
const MLX_DEPS = ['mlx-vlm==0.8.1', 'huggingface_hub'];
const LOGS = CHECKOUT ? path.join(ROOT, '.logs') : path.join(HOME, 'logs');

// ---------------------------------------------------------------- options
const opt = { d1: true, rows: true, learner: true, setupOnly: false, open: true, port: 8765, host: '127.0.0.1' };
const argv = process.argv.slice(2);
for (let i = 0; i < argv.length; i++) {
  const a = argv[i];
  if (a === '--no-d1') opt.d1 = false;
  else if (a === '--no-rows') opt.rows = false;
  else if (a === '--no-learner') opt.learner = false;
  else if (a === '--setup') opt.setupOnly = true;
  else if (a === '--no-open') opt.open = false;
  else if (a === '--port') opt.port = Number(argv[++i]);
  else if (a === '--host') opt.host = String(argv[++i] || '');
  else if (a === '--version' || a === '-v') { console.log(PKG.version); process.exit(0); }
  else if (a === '--help' || a === '-h') {
    console.log(fs.readFileSync(__filename, 'utf8').split('\n').slice(1, 12).map((l) => l.replace(/^\/\/ ?/, '')).join('\n'));
    process.exit(0);
  } else { console.error(`unknown option: ${a} (see --help)`); process.exit(1); }
}
if (!Number.isInteger(opt.port) || opt.port < 1 || opt.port > 65535) { console.error('--port needs a number'); process.exit(1); }
if (!opt.d1) opt.rows = false;
// d1-2B: Liquid's 8-bit MLX build on Apple Silicon (twice as fast, same answers), the regular PyTorch build elsewhere,
// which wants a GPU (NVIDIA CUDA) for speed. NAEP_ROWS_BUILD=mlx|pytorch overrides the choice.
const ROWS_BUILD = process.env.NAEP_ROWS_BUILD || (APPLE_SILICON ? 'mlx' : 'pytorch');

// ---------------------------------------------------------------- Python
const bin = (venv, name) => (WIN ? path.join(venv, 'Scripts', `${name}.exe`) : path.join(venv, 'bin', name));
const works = (py, code) => fs.existsSync(py) && spawnSync(py, ['-c', code], { stdio: 'ignore' }).status === 0;

function run(cmd, args) {
  const r = spawnSync(cmd, args, { stdio: 'inherit', cwd: ROOT });
  if (r.status !== 0) { console.error(`\nThis step failed: ${cmd} ${args.join(' ')}`); process.exit(1); }
}

function python312() {
  const tries = [];
  if (process.env.NAEP_PYTHON) tries.push([process.env.NAEP_PYTHON, []]);
  tries.push(['python3.12', []]);
  if (WIN) tries.push(['py', ['-3.12']]);
  tries.push(['python3', []], ['python', []]);
  for (const [cmd, pre] of tries) {
    const r = spawnSync(cmd, [...pre, '-c', 'import sys; print("%d.%d" % sys.version_info[:2])'], { encoding: 'utf8' });
    if (r.status === 0 && r.stdout.trim() === '3.12') return [cmd, pre];
  }
  console.error('Python 3.12 is needed. Install it (macOS: brew install python@3.12; Windows and Linux: python.org), '
    + 'then run this again. To use a particular Python, set NAEP_PYTHON to its path.');
  process.exit(1);
}

function venv(dir, deps, check, what) {
  if (works(bin(dir, 'python'), check)) return;
  const [base, pre] = python312();
  console.log(`== First run: building ${what} in ${dir} (a few minutes)`);
  fs.rmSync(dir, { recursive: true, force: true });
  fs.mkdirSync(path.dirname(dir), { recursive: true });
  run(base, [...pre, '-m', 'venv', dir]);
  run(bin(dir, 'python'), ['-m', 'pip', 'install', '--quiet', '--upgrade', 'pip']);
  run(bin(dir, 'python'), ['-m', 'pip', 'install', ...deps]);
}

// a checkout may keep a working .venv of its own
const LOCAL = path.join(ROOT, '.venv');
const VENV = CHECKOUT && works(bin(LOCAL, 'python'), 'import von') ? LOCAL : (process.env.NAEP_VENV || path.join(HOME, 'venv'));
venv(VENV, PY_DEPS, 'import von, setfit', 'the Python environment');
const PY = bin(VENV, 'python');
// the MLX build of d1-2B runs in its own environment
const MLX_VENV = process.env.NAEP_MLX_VENV || path.join(HOME, 'mlx-venv');
if (opt.rows && ROWS_BUILD === 'mlx') venv(MLX_VENV, MLX_DEPS, 'import mlx_vlm', 'the MLX environment for d1-2B');

// ---------------------------------------------------------------- trained classifiers
// The two small classifiers (misreadings and off-topic questions) are built here on the first run, from the labeled
// questions in eval/, and again only when those questions or the training script change. Changes are found by a
// fingerprint of those files stored beside the model, not by file dates, which a fresh clone resets. A checkout keeps
// them in server/models; an installed copy keeps them in ~/.naep-jev/models, since its own folder may be read-only.
const LOCAL_MODELS = path.join(ROOT, 'server', 'models');
const builtIn = (dir) => fs.existsSync(path.join(dir, 'flag_model', 'heads.joblib')) && fs.existsSync(path.join(dir, 'relevance.joblib'));
const MODELS = process.env.NAEP_MODELS_DIR || (CHECKOUT || builtIn(LOCAL_MODELS) ? LOCAL_MODELS : path.join(HOME, 'models'));
process.env.NAEP_MODELS_DIR = MODELS;  // read by the training scripts and the app
const FLAG_MODEL = path.join(MODELS, 'flag_model', 'heads.joblib');
const REL_MODEL = path.join(MODELS, 'relevance.joblib');
const STAMP = path.join(MODELS, 'flag_model', 'trained_on.sha256');
const EVAL = path.join(ROOT, 'eval');
const CAN_TRAIN = fs.existsSync(path.join(EVAL, 'flag_classifier.py'));
function fingerprint(files) {
  const h = crypto.createHash('sha256');
  for (const f of [...files].sort()) {
    h.update(path.basename(f));
    h.update(fs.readFileSync(f, 'utf8').replace(/\r\n/g, '\n'));  // the same on Windows checkouts
  }
  return h.digest('hex');
}
if (CAN_TRAIN) {
  const inputs = ['flag_classifier.py', 'questions.csv', 'pairs.csv', 'train_new_types.csv',
    ...fs.readdirSync(EVAL).filter((f) => /^heldout.*\.csv$/.test(f))].map((f) => path.join(EVAL, f)).filter((f) => fs.existsSync(f));
  const now = fingerprint(inputs);
  if (fs.existsSync(FLAG_MODEL) && !fs.existsSync(STAMP)) fs.writeFileSync(STAMP, now + '\n');  // a model from before stamps
  if (!fs.existsSync(FLAG_MODEL) || fs.readFileSync(STAMP, 'utf8').trim() !== now) {
    console.log(`== Building the misreading classifier in ${MODELS} (a few minutes; again only when its training questions change)`);
    run(PY, ['eval/flag_classifier.py', 'train']);
    fs.writeFileSync(STAMP, now + '\n');
  }
  if (!fs.existsSync(REL_MODEL)) {
    console.log('== Building the off-topic classifier (about a minute)');
    run(PY, ['eval/relevance_classifier.py', 'train']);
  }
} else if (!fs.existsSync(FLAG_MODEL) || !fs.existsSync(REL_MODEL)) {
  console.error(`The trained classifiers are missing (${MODELS}), and this copy has no eval/ folder to build them from.`);
  process.exit(1);
}

if (opt.setupOnly) { console.log(`== Setup done. Start with: ${CHECKOUT ? './start.sh (or npm start)' : 'generative-naep'}`); process.exit(0); }

// ---------------------------------------------------------------- servers
const children = [];
const env = { ...process.env };
if (!CHECKOUT) {
  env.NAEP_CACHE_DIR = env.NAEP_CACHE_DIR || path.join(HOME, 'cache', 'naep');
  env.NAEP_LOG_DIR = env.NAEP_LOG_DIR || LOGS;
}
fs.mkdirSync(LOGS, { recursive: true });

function stopAll() {
  for (const c of children) { try { c.kill(); } catch { /* already gone */ } }
}
process.on('exit', stopAll);
for (const sig of ['SIGINT', 'SIGTERM']) process.on(sig, () => { console.log('\n== Stopped.'); process.exit(130); });

const listening = (port) => new Promise((resolve) => {
  const s = net.connect({ port, host: '127.0.0.1' });
  s.setTimeout(800);
  s.once('connect', () => { s.destroy(); resolve(true); });
  s.once('timeout', () => { s.destroy(); resolve(false); });
  s.once('error', () => resolve(false));
});

// a program on the port counts as this app only if it answers /api/health with the decision engines
const ours = (port) => new Promise((resolve) => {
  const req = http.get({ host: '127.0.0.1', port, path: '/api/health', timeout: 3000 }, (res) => {
    let body = '';
    res.on('data', (d) => { body += d; });
    res.on('end', () => resolve(body.includes('"engines"')));
  });
  req.on('timeout', () => { req.destroy(); resolve(false); });
  req.on('error', () => resolve(false));
});

async function start(name, port, cmd, args, extra = {}) {
  if (await listening(port)) { console.log(`   ${name}: already running on port ${port}`); return; }
  const log = path.join(LOGS, `${name}.log`);
  const out = fs.openSync(log, 'w');
  const c = spawn(cmd, args, { cwd: ROOT, env: { ...env, ...extra }, stdio: ['ignore', out, out], windowsHide: true });
  c.on('error', (e) => console.error(`   ${name} didn't start: ${e.message}`));
  children.push(c);
  console.log(`   ${name}: starting on port ${port} (log: ${log})`);
}

function openBrowser(url) {
  const [cmd, args] = process.platform === 'darwin' ? ['open', [url]] : WIN ? ['cmd', ['/c', 'start', '', url]] : ['xdg-open', [url]];
  try { spawn(cmd, args, { stdio: 'ignore', detached: true }).unref(); } catch { /* no browser to open */ }
}

(async () => {
  console.log('== Starting servers');
  const device = APPLE_SILICON ? 'mps' : 'cpu';
  await start('von', 8000, bin(VENV, 'von'), ['serve', '--host', '127.0.0.1', '--port', '8000', '--device', device, '--noul-decision', 'raw', '--no-chains']);
  if (opt.d1) await start('d1', 8001, PY, ['server/d1_server.py']);
  if (opt.rows && ROWS_BUILD === 'mlx') {
    await start('d1-2b-mlx', 8004, bin(MLX_VENV, 'python'), ['server/d1_mlx_server.py']);
    // the tested setup: d1-2B reads the rows, d1-omni-600M everything else, best-F1 cutoffs, states-or-ask gate
    Object.assign(env, { DECISION_ROWS: 'on', ROWS_MODEL: 'd1-2b-mlx', ROWS_FROZEN: 'frozen_d1-2b-mlx.json', ROWS_TRUST: 'point' });
  } else if (opt.rows) {
    // the same model in PyTorch, at the revision and precision its cutoffs were set on (server/frozen/frozen_d1-2b.json)
    await start('d1-2b', 8002, PY, ['server/d1_server.py'], {
      D1_MODEL_ID: 'LiquidAI/d1-2B', D1_REVISION: 'a6bce774e6dde338dcc3036ceb5d91f78bf4c19e', D1_PORT: '8002', D1_DTYPE: 'bf16' });
    Object.assign(env, { DECISION_ROWS: 'on', ROWS_MODEL: 'd1-2b', ROWS_FROZEN: 'frozen_d1-2b.json', ROWS_TRUST: 'point' });
  }
  // how each tool is shown follows the person's statistical, visualization and uncertainty literacy (server/learner.py)
  if (opt.learner) env.LEARNER = 'on';

  let port = opt.port;
  while (await listening(port) && !(await ours(port))) {
    console.log(`   port ${port} is used by another program; trying ${port + 1}`);
    port += 1;
  }
  env.PORT = String(port);
  env.HOST = opt.host;
  await start('app', port, PY, ['server/app.py']);
  for (let i = 0; i < 90 && !(await ours(port)); i++) await new Promise((r) => setTimeout(r, 1000));
  if (!(await ours(port))) {
    const log = path.join(LOGS, 'app.log');
    console.error("The app didn't start. Last lines of its log:\n" + (fs.existsSync(log) ? fs.readFileSync(log, 'utf8').split('\n').slice(-20).join('\n') : '(no log)'));
    process.exit(1);
  }
  const url = `http://localhost:${port}`;
  console.log(`== Ready: ${url}  (the first question downloads model weights, about 3 GB, once${opt.rows ? `; d1-2B adds ${ROWS_BUILD === 'mlx' ? '2.2' : 'about 5'} GB` : ''})`);
  if (opt.host !== '127.0.0.1') console.log(`   Other computers: http://<this computer's address>:${port}`);
  console.log('   Ctrl-C to stop.');
  if (opt.open) openBrowser(url);
})();
