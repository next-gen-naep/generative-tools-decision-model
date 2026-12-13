import { RENDERERS, SUPPORTS_INLINE, tileCsv, tileRows } from './tiles.js';
import { SERIES, hideTip } from './charts.js';
import { announce } from './advanced.js';

const $ = (id) => document.getElementById(id);
const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));

// home-page ideas: a few at a time, rotating. Each set mixes a plain question, one that opens a particular tool, and
// one built on a common wrong assumption, so any set shows what the app does differently.
const IDEAS = [
  ['How has Texas 8th grade math changed since 2003?',
    'Which states score highest in 4th grade reading?',
    'Only 30% of 8th graders are proficient in reading, so 70% are below grade level, right?'],
  ['how are kids doing in reading',
    "Is Ohio's 4th grade reading score higher than Indiana's?",
    'Did the pandemic cause reading scores to drop?'],
  ['Has the Black-White gap in 8th grade math in Georgia narrowed since 2003?',
    'How does Los Angeles compare with the large-city average in 8th grade reading?',
    'Proficiency went from 20% to 25%, so is that a 5 percent increase?'],
  ['What share of 8th graders are proficient in reading?',
    'Did low-performing 4th grade readers fall further behind than high performers since 2019?',
    "Massachusetts is number one in reading, so it's the best state for schools."],
  ['Is the drop in Texas 8th grade math since 2019 statistically significant?',
    'Is Massachusetts really the top state in 4th grade reading, or could others be tied?',
    'Texas says most students passed STAAR, so why are NAEP results lower?'],
  ['What does NAEP Proficient mean?',
    "Small states have noisy results. How much does sample size matter for Wyoming's 8th grade math score?",
    'Why does Massachusetts score higher than Mississippi in 4th grade reading?'],
];
const TOGGLE_LABELS = { show_significance: 'Show significance markers', annotate_pandemic: 'Mark the COVID-19 period' };
const ENGINE_LABELS = { von: 'Von', d1: 'd1-omni', compare: 'Compare' };

let current = null;      // spec on screen
let compareResult = null;
let lastPrompt = '';
let forced = [];
let overrides = {};
let engine = 'd1';
let viewEngine = 'd1';  // which side of a comparison is drawn
// this tab's recent questions, as the literacy read saw them (never shown as levels); lets Next steps note
// progress and avoid repeating itself. Per-tab convenience only: works without storage.
let qHistory = [];
try { qHistory = JSON.parse(sessionStorage.getItem('gn-history') || '[]'); } catch { qHistory = []; }
// a random id for this tab's session (no account, nothing personal): lets the local log pair a question with the next one
let sessionId = null;
try { sessionId = sessionStorage.getItem('gn-session'); } catch { /* storage unavailable */ }
if (!sessionId) {
  sessionId = Math.random().toString(36).slice(2, 12);
  try { sessionStorage.setItem('gn-session', sessionId); } catch { /* storage unavailable */ }
}
// ?supports=classic|new pins the supports version (for comparing); otherwise the server assigns one per session
const armParam = new URLSearchParams(location.search).get('supports');
function logEvent(event, data = {}) {
  fetch('/api/log', { method: 'POST', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ session: sessionId, event, prompt: lastPrompt, ...data }) }).catch(() => {});
}
// tiles the person pinned stay in every bento this session (they choose; the system doesn't guess)
let pins = [];
try { pins = JSON.parse(sessionStorage.getItem('gn-pins') || '[]'); } catch { pins = []; }
function togglePin(type) {
  pins = pins.includes(type) ? pins.filter((x) => x !== type) : [...pins, type];
  try { sessionStorage.setItem('gn-pins', JSON.stringify(pins)); } catch { /* storage unavailable */ }
  logEvent('pin', { tile: type });
}
function noteExplored(what) {
  const last = qHistory.at(-1);
  if (!last) return;
  last.explored = [...new Set([...(last.explored || []), what])];
  try { sessionStorage.setItem('gn-history', JSON.stringify(qHistory)); } catch { /* storage unavailable */ }
}
// what the person did inside a tool ("samples:simulate", "hops:trend"): the learner profile reads it as evidence
// that they reason about that tool's dynamic (server/learner.py)
function noteDid(kind, tool) {
  const last = qHistory.at(-1);
  if (!last) return;
  const did = `${kind}:${tool}`;
  if ((last.did || []).includes(did)) return;
  last.did = [...(last.did || []), did];
  try { sessionStorage.setItem('gn-history', JSON.stringify(qHistory)); } catch { /* storage unavailable */ }
  logEvent('did', { did });
}
function noteGuess(correct) {
  const last = qHistory.at(-1);
  if (!last) return;
  last.guess = correct;
  try { sessionStorage.setItem('gn-history', JSON.stringify(qHistory)); } catch { /* storage unavailable */ }
}
function noteOpened(id) {
  const last = qHistory.at(-1);
  if (!last) return;
  last.opened = [...new Set([...(last.opened || []), id])];
  try { sessionStorage.setItem('gn-history', JSON.stringify(qHistory)); } catch { /* storage unavailable */ }
}
function remember(spec) {
  const lit = spec.literacy, grow = spec.tiles?.find((t) => t.type === 'grow');
  if (!lit || qHistory.at(-1)?.prompt === spec.prompt) return;
  qHistory.push({ prompt: spec.prompt, said: Object.values(lit.facets || {}).filter((x) => x.value >= 1).length,
    critical: !!(lit.doubt_cue || lit.uncertainty_cue) && !lit.misconceptions.length, technical: lit.technical_terms.length > 0,
    flags: lit.misconceptions.map((m) => m.id), step: grow?.props.step,
    cards: (spec.tiles || []).flatMap((t) => t.supports.map((c) => c.id)), opened: [],
    tiles: (spec.tiles || []).map((t) => t.type),
    uses: lit.uses || [],
    settings: spec.settings ? { places: spec.settings.places, with_nation: spec.settings.with_nation, grade: spec.settings.grade, subject: spec.settings.subject } : null,
    support: lit.support, support_by: lit.support_set_by,
    invites: !!(spec.tiles || []).find((t) => t.type === 'followups' && t.props.explore?.length), explored: [], did: [] });
  qHistory = qHistory.slice(-8);
  try { sessionStorage.setItem('gn-history', JSON.stringify(qHistory)); } catch { /* storage unavailable */ }
}

// ------------------------------------------------------------------ boot
// the ideas rotate every few seconds; they stop while the pointer or focus is on them, while the tab is hidden, when
// the person presses pause, and always for people who ask their system for reduced motion
(function ideas() {
  const root = $('ideas'), track = root.querySelector('.ideas-track'), dots = root.querySelector('.ideas-dots');
  const pause = root.querySelector('.ideas-pause');
  const slides = IDEAS.map((qs, i) => {
    const slide = document.createElement('div');
    slide.className = 'ideas-slide';
    slide.setAttribute('role', 'group');
    slide.setAttribute('aria-roledescription', 'slide');
    slide.setAttribute('aria-label', `${i + 1} of ${IDEAS.length}`);
    for (const q of qs) {
      const b = document.createElement('button');
      b.type = 'button'; b.className = 'chip'; b.textContent = q;
      b.addEventListener('click', () => ask(q));
      slide.append(b);
    }
    track.append(slide);
    const d = document.createElement('button');
    d.type = 'button'; d.className = 'ideas-dot'; d.setAttribute('aria-label', `Show ideas ${i + 1} of ${IDEAS.length}`);
    d.addEventListener('click', () => show(i, true));
    dots.append(d);
    return slide;
  });
  let at = Math.floor(Math.random() * IDEAS.length), stopped = false, held = false, timer = null;
  const still = matchMedia('(prefers-reduced-motion: reduce)');
  function show(i, byHand) {
    at = (i + IDEAS.length) % IDEAS.length;
    slides.forEach((s, j) => { s.classList.toggle('on', j === at); s.inert = j !== at; });
    [...dots.children].forEach((d, j) => d.setAttribute('aria-current', j === at ? 'true' : 'false'));
    if (byHand) { stopped = true; sync(); }
  }
  function sync() {
    clearInterval(timer);
    const auto = !stopped && !held && !still.matches && !document.hidden && !$('hero').hidden;
    if (auto) timer = setInterval(() => show(at + 1), 7000);
    pause.hidden = still.matches;
    pause.setAttribute('aria-pressed', stopped ? 'true' : 'false');
    pause.setAttribute('aria-label', stopped ? 'Rotate ideas' : 'Pause ideas');
    pause.dataset.state = stopped ? 'stopped' : 'playing';
  }
  root.querySelector('.ideas-prev').addEventListener('click', () => show(at - 1, true));
  root.querySelector('.ideas-next').addEventListener('click', () => show(at + 1, true));
  pause.addEventListener('click', () => { stopped = !stopped; sync(); });
  root.addEventListener('pointerenter', () => { held = true; sync(); });
  root.addEventListener('pointerleave', () => { held = false; sync(); });
  root.addEventListener('focusin', () => { held = true; sync(); });
  root.addEventListener('focusout', (e) => { if (!root.contains(e.relatedTarget)) { held = false; sync(); } });
  document.addEventListener('visibilitychange', sync);
  still.addEventListener?.('change', sync);
  show(at);
  sync();
})();
$('hero-form').addEventListener('submit', (e) => { e.preventDefault(); ask($('hero-input').value); });
$('bar-form').addEventListener('submit', (e) => { e.preventDefault(); ask($('bar-input').value); });
document.addEventListener('click', (e) => { if (!e.target.closest('.popover, [data-pop]')) closePopover(); });
document.addEventListener('keydown', (e) => { if (e.key === 'Escape' && !$('popover').hidden) closePopover(true); });
let resizeT;
let lastW = innerWidth;
addEventListener('resize', () => {  // a height-only change (mobile address bar, zoom) keeps the grid as it is
  if (innerWidth === lastW) return;
  lastW = innerWidth; clearTimeout(resizeT); resizeT = setTimeout(() => current && keepFocus($('bento'), () => renderBento(current)), 150);
});

const params = new URLSearchParams(location.search);
if (ENGINE_LABELS[params.get('engine')]) engine = params.get('engine');
document.querySelectorAll('#engines button').forEach((b) => {
  b.setAttribute('aria-pressed', String(b.dataset.engine === engine));
  b.addEventListener('click', () => {
    engine = b.dataset.engine;
    document.querySelectorAll('#engines button').forEach((x) => x.setAttribute('aria-pressed', String(x === b)));
    if (lastPrompt) ask(lastPrompt, [], { keep: true });
  });
});

fetch('/api/health').then((r) => r.json()).then((h) => {
  for (const [id, e] of Object.entries(h.engines)) {
    const b = document.querySelector(`#engines [data-engine="${id}"]`);
    if (!b) continue;
    b.classList.toggle('down', !e.ok);
    b.title = `${e.label}: ${e.ok ? `up (${e.ms} ms)` : 'not running, keyword fallback'}`;
  }
}).catch(() => {});

// one tool on its own, for the gallery of versions (eval/gallery.py): ?q=...&solo=trend&force=trend:glance&support=guided
const solo = params.get('solo');
if (solo) {
  document.body.dataset.solo = solo;
  if (params.get('support')) overrides = { support: params.get('support') };
  if (params.get('set')) for (const kv of params.get('set').split(',')) { const [k, v] = kv.split(':'); overrides[k] = v; }
}
if (params.get('q')) ask(params.get('q'), (params.get('force') || '').split(',').filter(Boolean), { keep: !!solo });

// ------------------------------------------------------------------ ask
async function ask(prompt, force = [], { keep = false, reveal = null } = {}) {
  prompt = (prompt || '').trim();
  if (!prompt) return;
  if (prompt !== lastPrompt && !keep) { forced = []; overrides = {}; }
  forced = [...new Set([...forced, ...force])];
  lastPrompt = prompt;
  $('hero').hidden = true; $('result').hidden = false; $('bar-form').hidden = false;
  $('bar-input').value = prompt;
  const qs = new URLSearchParams({ q: prompt });
  if (engine !== 'd1') qs.set('engine', engine);
  if (armParam) qs.set('supports', armParam);
  history.replaceState(null, '', `?${qs}`);
  closePopover(); hideTip();
  // opening one more tool keeps the page in place (no skeletons) and brings the new tool into view when it arrives
  if (reveal && current) { $('bento').setAttribute('aria-busy', 'true'); announce('Opening the tool…'); }
  else showLoading();
  document.querySelectorAll('.btn-primary').forEach((b) => { b.disabled = true; });
  try {
    if (engine === 'compare') {
      const r = await fetch('/api/compare', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ prompt }) });
      const res = await r.json();
      if (!r.ok) throw new Error(res.error || r.statusText);
      compareResult = res;
      if (!res.specs[viewEngine]) viewEngine = res.engines[0];
      current = res.specs[viewEngine];
    } else {
      compareResult = null;
      const r = await fetch('/api/compose', { method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ prompt, engine, force_tiles: [...new Set([...forced, ...pins])], overrides, session: sessionId, arm: armParam || undefined,
          history: qHistory.filter((x) => x.prompt !== prompt).slice(-5) }) });
      const spec = await r.json();
      if (!r.ok) throw new Error(spec.error || r.statusText);
      current = spec;
      if (!spec.offtopic) remember(spec);
    }
    render(current);
    if (reveal) revealTile(reveal);
  } catch (err) {
    // plain words and a way back in, not the browser's own error text
    const offline = err instanceof TypeError || /fetch|network/i.test(err.message);
    $('bento').innerHTML = `<div class="tile tile--W tile--error" role="alert"><p><b>${offline ? "Couldn't reach the server." : "This answer couldn't be put together."}</b>
      ${offline ? 'Check your connection, then try again.' : 'Trying again often works; rewording the question can help too.'}</p>
      <p><button type="button" class="chip" data-retry>Try again</button></p><p class="muted" style="font-size:12px">Details: ${esc(err.message)}</p></div>`;
    $('bento').querySelector('[data-retry]').addEventListener('click', () => ask(prompt, force, { keep: true, reveal }));
  } finally {
    $('bento').removeAttribute('aria-busy');
    document.querySelectorAll('.btn-primary').forEach((b) => { b.disabled = false; });
  }
}

// a tool opened from a move or "Add a view": scroll it into view, move focus to it and mark it briefly
const tileType = (id) => String(id).split(':')[0];
function revealTile(id) {
  const el = $('bento').querySelector(`.tile[data-type="${tileType(id)}"]`);
  if (!el) return;
  const reduce = window.matchMedia?.('(prefers-reduced-motion: reduce)').matches;
  el.scrollIntoView({ block: el.offsetHeight > innerHeight * 0.8 ? 'start' : 'nearest', behavior: reduce ? 'auto' : 'smooth' });
  el.tabIndex = -1; el.focus({ preventScroll: true });
  el.classList.add('tile--new');
  setTimeout(() => el.classList.remove('tile--new'), 2400);
}

function refine(change) {
  if (change.support) logEvent('support_change', { support: change.support });
  overrides = { ...overrides, ...change };
  if (engine === 'compare') engine = viewEngine;  // refinements apply to one engine
  document.querySelectorAll('#engines button').forEach((x) => x.setAttribute('aria-pressed', String(x.dataset.engine === engine)));
  ask(lastPrompt, [], { keep: true });
}

function showLoading() {
  const what = engine === 'compare' ? 'Asking both decision models' : 'Reading the question, choosing tools';
  $('understood').innerHTML = `<p class="status-line">${what}, fetching NAEP data…</p>`;
  $('notice').hidden = true;
  $('compare').hidden = true;
  $('bento').innerHTML = [[3, 1], [1, 1], [2, 2], [2, 1], [2, 1], [2, 2], [1, 2], [1, 2]].map(([w, h]) => `<div class="skeleton" style="grid-column: span ${w}; grid-row: span ${h}"></div>`).join('');
  $('trace-body').innerHTML = '';
}

// ------------------------------------------------------------------ render
function render(spec) {
  $('result-title').textContent = `Results for: ${spec.prompt}`;
  if (spec.offtopic) { renderOfftopic(spec); return; }
  renderUnderstood(spec);
  const notes = [];
  if (spec.illustrative) notes.push('Some NAEP data could not be fetched live; parts of this view use illustrative made-up numbers.');
  if (spec.trace.fallback) notes.push(`The decision server for ${ENGINE_LABELS[spec.engine] || spec.engine} isn't running, so a crude keyword fallback chose these tiles.`);
  $('notice').hidden = !notes.length;
  $('notice').textContent = notes.join(' ');
  renderCompare();
  renderBento(spec);
  announce(`${spec.tiles.filter((t) => !t.offered).length} tools for: ${spec.prompt}`);
  renderSubjectBar(spec);
  renderTrace(spec);
}

// no subject named: the tools open with mathematics, and this bar offers the others, so nothing is guessed silently
function renderSubjectBar(spec) {
  const bar = spec.subject_bar;
  if (!bar) return;
  const el = document.createElement('div');
  el.className = 'subject-bar';
  el.style.gridColumn = '1 / -1';
  el.innerHTML = `<p><b>${esc(bar.why)}</b> Other subjects:</p><div class="subject-bar-offers"></div>
    <p class="small">${esc(bar.else)} <a href="${esc(bar.nde)}" target="_blank" rel="noopener">NAEP Data Explorer</a></p>`;
  const wrap = el.querySelector('.subject-bar-offers');
  for (const o of bar.offers) {
    const b = document.createElement('button'); b.type = 'button'; b.className = 'near-offer'; b.textContent = o.label;
    b.addEventListener('click', () => {
      logEvent('near_offer', { from: spec.prompt, to: o.prompt });
      overrides = { ...o.overrides }; ask(o.prompt, [], { keep: true });
    });
    wrap.append(b);
  }
  $('bento').prepend(el);
}

// a question that isn't about NAEP: say so, offer examples, build nothing
function renderOfftopic(spec) {
  $('understood').innerHTML = '';
  $('support-slot').hidden = true;
  $('notice').hidden = true;
  $('compare').hidden = true;
  const bento = $('bento');
  bento.innerHTML = '';
  const card = document.createElement('article');
  card.className = 'tile offtopic';
  card.style.gridColumn = '1 / -1';
  // a question about data this tool doesn't have: what is missing, why (when it teaches something), the nearest real
  // data as choices the person opens, and where the real data lives. Nothing is shown in its place unasked.
  const offers = spec.offers || [];
  card.innerHTML = `<div class="tile-head"><h2 class="tile-title">${esc(spec.title || 'Not a NAEP question')}</h2></div>
    <div class="tile-body"><p class="answer-text">${esc(spec.message)}</p>
    ${spec.explain ? `<p class="near-explain">${esc(spec.explain)}</p>` : ''}
    ${offers.length ? `<p class="small near-lead">${{ near: 'The closest data this tool has:', ask: 'Pick a subject:' }[spec.tier] || 'Related questions this tool can answer:'}</p>` : ''}
    <div class="fups${offers.length ? ' near-offers' : ''}"></div>
    ${spec.guard ? `<p class="small">The exact data may be in the <a href="${esc(spec.nde || '')}" target="_blank" rel="noopener">NAEP Data Explorer</a>.</p>` : ''}
    <p class="small muted">${esc(spec.relevance.why)}.</p></div>`;
  const wrap = card.querySelector('.fups');
  for (const o of offers) {
    const b = document.createElement('button'); b.type = 'button'; b.className = 'near-offer'; b.textContent = o.label;
    b.addEventListener('click', () => {
      logEvent('near_offer', { from: spec.prompt, to: o.prompt });
      overrides = { ...o.overrides }; ask(o.prompt || spec.prompt, [], { keep: true });
    });
    wrap.append(b);
  }
  for (const q of spec.suggestions || []) {
    const b = document.createElement('button'); b.type = 'button'; b.className = 'chip'; b.textContent = q;
    b.addEventListener('click', () => ask(q)); wrap.append(b);
  }
  bento.append(card);
  renderTrace(spec);
}

const SETTING_LABELS = { subject: 'Subject', grade: 'Grade', places: 'Where', from: 'Years', stat: 'Measure', group: 'Student groups', support: 'Support level' };
// tools the data checks look at (server/checks.py); kept for reference
const CHECKED_TILES = ['trend', 'keystat', 'compare', 'districts'];
const SOURCE_TILES = ['keystat', 'trend', 'compare', 'gap', 'map', 'districts', 'distribution', 'levels', 'table', 'uncertainty', 'simulate', 'who'];
// where each number comes from, on the tile itself (provenance changed how 40% of readers ranked charts: Peck et al. 2019)
// the years named are the ones the tile shows, and the significance clause appears only where something is tested
const ONE_YEAR = { compare: '*', map: ['rank', 'vs_national', 'vs_state'], districts: ['rank', 'vs_large_city'], distribution: ['latest'], levels: '*', keystat: ['single'],
  uncertainty: '*', who: '*', simulate: ['recovery', 'shrinkage', 'samplesize'] };
const TWO_YEARS = { keystat: ['change', 'context'], map: ['change'], districts: ['change'], distribution: ['change'], simulate: ['sampling'] };
const has = (m, t) => m[t.type] === '*' || (m[t.type] || []).includes(t.preset);
function tileTested(t) {
  const p = t.props || {};
  if (t.type === 'keystat') return t.preset !== 'single' && !!(p.sig || p.context?.sig);
  if (t.type === 'trend') return t.preset === 'steps' || t.preset === 'rigorous' || !!t.toggles?.show_significance;
  if (t.type === 'compare') return ['significance', 'dots', 'difference'].includes(t.preset) && (p.items || []).some((i) => i.sig);
  if (t.type === 'gap') return !!p.headline?.sig || (p.points || []).some((q) => q.latest_vs);
  if (t.type === 'map') return (p.states || []).some((s) => s.shade?.[t.preset]);
  return false;
}
const sourceLine = (spec, t) => {
  const q = spec?.query || {}, p = t?.props || {};
  const ys = [...(q.years || [])].sort((a, b) => a - b);
  const latest = p.latest ?? p.year ?? ys.at(-1), first = p.ref_year ?? p.ref ?? ys[0];
  const shown = !t ? ys.join('–')
    : has(ONE_YEAR, t) ? `${latest}`
    : has(TWO_YEARS, t) && !(t.type === 'simulate' && !p.compare_years && (p.items || []).length > 1) ? (first === latest ? `${latest}` : `${first} and ${latest}`)
    : t.type === 'table' && t.preset === 'compact' && p.years ? `${p.years.slice(-3)[0]}–${p.years.at(-1)}`
    : ys.length > 1 ? `${ys[0]}–${ys.at(-1)}` : `${ys[0] ?? ''}`;
  return `Source: NAEP ${q.subject || ''}, grade ${q.grade || ''}, ${shown}, NAEP Data Service.${t && tileTested(t) ? " Measurable means statistically significant by NAEP's own test." : ''}`;
};
const BAND_TOGGLES = ['show_band', 'show_significance'];  // switching these counts as using the chance tools
// every chart can be read as a table too (WCAG 1.1.1): the same rows as the CSV download, folded away by default
const NUMBERS_TILES = ['trend', 'compare', 'gap', 'distribution', 'map', 'districts', 'uncertainty', 'levels'];
const NUMBERS_VERSIONS = ['context', 'within', 'samplesize'];
// a "+" on a suggestion means it opens another tool: say so once, at the end of the row, and on each such chip
function opensKey(row) {
  const opens = row.querySelectorAll('.chip--opens');
  opens.forEach((b) => { if (!b.title) b.title = 'Opens another tool'; b.setAttribute('aria-description', 'opens another tool'); });
  if (opens.length) row.append(Object.assign(document.createElement('span'), { className: 'moves-note', textContent: '+ opens another tool' }));
}
// a table wider than its tile says so: a line above it, a fade at the cut edge, and row names that stay put
function scrollCues(root) {
  requestAnimationFrame(() => root.querySelectorAll('.table-wrap').forEach((w) => {
    if (w.dataset.cue || w.scrollWidth <= w.clientWidth + 2) return;
    w.dataset.cue = '1';
    w.classList.add('scrolls');
    Object.assign(w, { tabIndex: 0 });
    w.setAttribute('role', 'region'); w.setAttribute('aria-label', 'Table; scroll sideways to see every column');
    const hint = Object.assign(document.createElement('p'), { className: 'scroll-hint', textContent: 'Scroll sideways to see every column →' });
    hint.setAttribute('aria-hidden', 'true');
    w.before(hint);
    const edge = () => w.classList.toggle('at-end', w.scrollLeft + w.clientWidth >= w.scrollWidth - 2);
    w.addEventListener('scroll', edge, { passive: true }); edge();
  }));
}
function numbersTable(t) {
  const d = document.createElement('details');
  d.className = 'numbers';
  const rows = tileRows(t);
  if (!rows || rows.length < 2) return document.createComment('no numbers');
  d.innerHTML = '<summary>Show the numbers</summary>';
  d.addEventListener('toggle', () => {
    if (!d.open || d.querySelector('table')) return;
    const cell = (c) => (c === null || c === undefined || c === '' ? '—' : typeof c === 'number' ? (Number.isInteger(c) ? String(c) : c.toFixed(1)) : esc(c));
    d.insertAdjacentHTML('beforeend', `<div class="table-wrap"><table class="data"><thead><tr>${rows[0].map((c) => `<th scope="col">${esc(c)}</th>`).join('')}</tr></thead>
      <tbody>${rows.slice(1).map((r) => `<tr><th scope="row">${cell(r[0])}</th>${r.slice(1).map((c) => `<td>${cell(c)}</td>`).join('')}</tr>`).join('')}</tbody></table></div>`);
    scrollCues(d);
  });
  return d;
}

// the version of a tool that answers its worry question ("Which group moved?" -> both groups' averages)
const WORRY_VIEW = {
  gap: { preset: 'dumbbell', label: 'Show both groups' },
  distribution: { preset: 'change', label: 'Show the change at each level' },
  compare: { preset: 'dots', label: 'Show the margins of error' },
  who: { preset: 'within', label: 'Compare within groups' },
};
const GUESS_HIDES = ['answer', 'trend', 'table', 'gap'];  // tiles that would give the change away before a guess
const guessPending = (spec) => !!spec && !spec._guessed && !!spec.tiles?.find((t) => t.type === 'keystat' && t.props.guess);  // tiles the server checks for significance and ranking cautions
const SUPPORT_SHORT = { guided: 'Guided', standard: 'Standard', advanced: 'Advanced' };

function renderUnderstood(spec) {
  const q = spec.query, st = spec.settings;
  const tag = (key, text) => `<button type="button" class="tag tag--edit" data-pop="set" data-set="${key}" title="Change ${SETTING_LABELS[key].toLowerCase()}">${esc(text)}</button>`;
  let html = `<span class="lbl">Understood as</span>` +
    tag('subject', q.subject) + tag('grade', `Grade ${q.grade}`) + tag('places', q.places.join(', ')) +
    tag('from', `${q.years[0]}–${q.years[1]}`) + tag('stat', q.statistic) + tag('group', q.group === 'All students' ? 'All students' : `By ${q.group.toLowerCase()}`);
  const lit = spec.literacy;
  const slot = $('support-slot');
  slot.hidden = !lit;
  if (lit) {
    slot.innerHTML = `<button type="button" class="support-btn lit-${lit.support}" data-pop="set" data-set="support" aria-expanded="false" title="Support level: how much explanation the answer includes">
      ${spec.learner ? `<span class="support-k">Showing</span> ${esc(spec.learner.unc_label)} · ` : '<span class="support-k">Support</span> '}${SUPPORT_SHORT[lit.support]}<svg width="10" height="10" viewBox="0 0 10 10" aria-hidden="true"><path d="M2 3.5 5 6.5 8 3.5" fill="none" stroke="currentColor" stroke-width="1.4" stroke-linecap="round"/></svg></button>`;
    slot.querySelector('[data-set]').addEventListener('click', (e) => openSetting(e.currentTarget, 'support', spec));
  }
  if (Object.keys(overrides).length) html += `<button type="button" class="chip chip--ghost" id="reset-ov">Reset to model's reading</button>`;
  const avail = spec.available.filter((a) => !(current._removed || []).includes(a.id));
  const removed = (spec._removed || []).map((id) => ({ id, title: spec._removedTitles[id], p: null }));
  const offer = [...avail, ...removed];
  if (offer.length) {
    html += `<span class="row-break"></span><span class="lbl">Add a view</span>` +
      offer.map((a) => `<button type="button" class="chip chip--add" data-add="${a.id}" title="${a.p === null ? 'You removed this view' : `Possibly relevant (model ${Math.round(a.p * 100)}%), not shown by default`}">${esc(a.title)}</button>`).join('');
  }
  const earlier = qHistory.filter((x) => x.prompt !== spec.prompt).slice(-4).reverse();
  if (earlier.length && spec.supports_mode !== 'classic') {
    html += `<span class="row-break"></span><span class="lbl">Earlier this session</span>` +
      earlier.map((x) => `<button type="button" class="chip chip--ghost chip--past" data-past="${esc(x.prompt)}" title="Ask this again">${esc(x.prompt.length > 60 ? x.prompt.slice(0, 57) + '…' : x.prompt)}</button>`).join('');
  }
  $('understood').innerHTML = html;
  $('understood').querySelectorAll('[data-past]').forEach((b) => b.addEventListener('click', () => ask(b.dataset.past)));
  $('understood').querySelectorAll('[data-add]').forEach((b) => b.addEventListener('click', () => {
    const id = b.dataset.add;
    if ((current._removed || []).includes(id)) {
      current._removed = current._removed.filter((x) => x !== id);
      current.tiles.splice(Math.min(current._removedIndex[id], current.tiles.length), 0, current._removedTiles[id]);
      renderUnderstood(current); renderBento(current);
    } else ask(lastPrompt, [id], { keep: true, reveal: id });
  }));
  $('understood').querySelectorAll('[data-set]').forEach((b) => b.addEventListener('click', (e) => openSetting(e.currentTarget, b.dataset.set, spec)));
  $('reset-ov')?.addEventListener('click', () => { overrides = {}; ask(lastPrompt, [], { keep: true }); });
}

function openSetting(anchor, key, spec) {
  const st = spec.settings, opt = spec.options;
  let html = `<h4>${SETTING_LABELS[key]}</h4>`;
  if (key === 'support') {
    const lit = spec.literacy;
    const label = (x) => x.label.split(' (')[0].toLowerCase();
    const f = Object.values(lit.facets || {});
    const said = f.filter((x) => x.value >= 1).map(label), unsaid = f.filter((x) => !x.value).map(label);
    const why = [];
    if (said.length >= 4) why.push(`Says ${said.join(', ')}`);
    else if (unsaid.length) why.push(`Doesn't say ${unsaid.join(', ')}; the bento fills these in`);
    if (lit.technical_terms.length) why.push(`Uses technical terms (${lit.technical_terms.slice(0, 3).map(esc).join(', ')})`);
    else if (lit.uncertainty_cue || lit.doubt_cue) why.push('Asks whether a difference is real or who was tested');
    for (const m of lit.misconceptions) why.push(`${esc(m.label)}: an explanation card was added`);
    if (lit.doubted?.length) why.push(`Checks ${lit.doubted.map((m) => esc(label(m))).join(', ')} rather than assuming it`);
    const meter = (k, v) => `<div class="lit-row"><span>${esc(k)}</span><span class="meter"><i style="width:${Math.round(v * 100)}%"></i></span><span>${Math.round(v * 100)}%</span></div>`;
    html = `<h4>Support level ${lit.support_set_by === 'you' ? '<span class="muted">(set by you)</span>' : ''}</h4>
      <div role="radiogroup">${Object.entries(spec.options.support).map(([k, v]) => `<button type="button" class="opt" role="radio" aria-checked="${k === lit.support}" data-val="${k}"><span><span class="t">${SUPPORT_SHORT[k]}</span><span class="d">${esc(v.split(': ')[1] || v)}</span></span></button>`).join('')}</div>
      ${why.length ? `<h4 class="pop-sub">Why ${SUPPORT_SHORT[lit.support]}</h4><ul class="why-list">${why.map((w) => `<li>${w}</li>`).join('')}</ul>` : ''}
      <details class="pop-details"><summary>How the question was read</summary>
        ${Object.entries(lit.signals).map(([k, v]) => meter(k, v)).join('')}
        ${lit.vis ? `<p class="small">Charts: ${esc(lit.vis.label)}${lit.vis.chart_terms.length ? `; chart words: ${lit.vis.chart_terms.map(esc).join(', ')}` : ''}${lit.vis.misleading_aware ? '; checks whether a display could mislead' : ''}</p>` : ''}
        ${lit.civic?.length ? `<p class="small">Civic statistics: ${lit.civic.map((c) => esc(c.label.toLowerCase())).join(', ')}</p>` : ''}
        ${lit.overruled?.length ? `<p class="small muted">Wording matched ${lit.overruled.map((m) => esc(label(m))).join(', ')}, but the trained classifier finds it very unlikely, so no card was added.</p>` : ''}
        ${lit.suspected?.length ? `<p class="small muted">The model also suspected ${lit.suspected.map((m) => esc(label(m))).join(', ')}, with nothing in the wording to back it.</p>` : ''}
      </details>`;
    const L = spec.learner;
    if (L) {  // what the app assumed about you, and the uncertainty view you can choose (open learner model)
      const kept = ' <span class="muted">(kept from your earlier questions)</span>';
      html = `<h4>What the app assumed</h4><ul class="why-list">
          <li>Statistics: ${esc(L.stat_note)}${L.stat_floor ? kept : ''}</li>
          <li>Charts: ${esc(L.vis_label)}</li>
          <li>Uncertainty: ${esc(L.unc_note)}${L.unc_floor ? kept : ''}${L.unc_set_by === 'you' ? ' <span class="muted">(set by you)</span>' : ''}</li></ul>
        <h4 class="pop-sub">Uncertainty view</h4>
        <div role="radiogroup">${Object.entries(L.unc_options).map(([k, o]) => `<button type="button" class="opt" role="radio" aria-checked="${k === L.unc}" data-unc="${k}"><span><span class="t">${esc(o.label)}</span><span class="d">${esc(o.desc)}</span></span></button>`).join('')}</div>
        <h4 class="pop-sub">Support level</h4>` + html.replace(/^<h4>[^]*?<\/h4>/, '');
    }
    openPopover(anchor, html, (pop) => {
      pop.querySelectorAll('[data-val]').forEach((b) => b.addEventListener('click', () => refine({ support: b.dataset.val })));
      pop.querySelectorAll('[data-unc]').forEach((b) => b.addEventListener('click', () => { logEvent('unc_change', { unc: b.dataset.unc }); refine({ unc: b.dataset.unc }); }));
    });
    return;
  }
  if (key === 'places') {
    const chosen = st.places;
    const names = { ...opt.places, ...(opt.districts || {}) };
    html += chosen.length ? `<div class="place-chips">${chosen.map((c) => `<span class="pchip">${esc(names[c] || c)}<button type="button" data-rm="${c}" aria-label="Remove ${esc(names[c] || c)}">×</button></span>`).join('')}</div>` : '<p class="muted">The nation</p>';
    if (Object.keys(opt.places).length) {
      const optsOf = (o) => Object.entries(o).filter(([c]) => !chosen.includes(c)).map(([c, n]) => `<option value="${c}">${esc(n)}</option>`).join('');
      const districtFocus = chosen[0] && (opt.districts || {})[chosen[0]];
      html += `<label class="field">Add a state or district <select data-add-place><option value="">Choose…</option>
          <optgroup label="States">${optsOf(opt.places)}</optgroup><optgroup label="Urban districts (TUDA)">${optsOf(opt.districts || {})}</optgroup></select></label>
        <label class="toggle"><input type="checkbox" data-nation ${st.with_nation ? 'checked' : ''}> Compare with ${districtFocus ? 'large cities' : 'the nation'}</label>`;
    } else {
      html += '<p class="muted">State results aren\'t available for this subject and grade.</p>';
    }
  } else {
    const options = key === 'from' ? Object.fromEntries(opt.from.map((y) => [y, `From ${y}`])) : opt[key];
    const cur = String(st[key]);
    html += `<div role="radiogroup">${Object.entries(options).map(([k, v]) => `<button type="button" class="opt" role="radio" aria-checked="${k === cur}" data-val="${k}"><span class="t">${esc(v)}</span></button>`).join('')}</div>`;
  }
  html += `<p class="muted small">Your choice overrides the model's reading for this question.</p>`;
  openPopover(anchor, html, (pop) => {
    pop.querySelectorAll('[data-val]').forEach((b) => b.addEventListener('click', () => {
      const v = b.dataset.val;
      refine({ [key]: key === 'grade' || key === 'from' ? +v : v });
    }));
    pop.querySelectorAll('[data-rm]').forEach((b) => b.addEventListener('click', () => refine({ places: st.places.filter((c) => c !== b.dataset.rm), with_nation: st.with_nation })));
    pop.querySelector('[data-add-place]')?.addEventListener('change', (e) => e.target.value && refine({ places: [...st.places, e.target.value], with_nation: st.with_nation }));
    pop.querySelector('[data-nation]')?.addEventListener('change', (e) => refine({ places: st.places, with_nation: e.target.checked }));
  });
}

function addPlace(code) {
  const st = current.settings;
  if (st.places.includes(code)) return;
  refine({ places: [...st.places, code].slice(-4), with_nation: st.with_nation || !st.places.length });
}

function colorMap(spec) {
  const keys = [];
  for (const t of spec.tiles) for (const s of (t.props?.series || [])) if (!keys.includes(s.key)) keys.push(s.key);
  for (const t of spec.tiles) for (const s of (t.props?.items || [])) if (s.key && !keys.includes(s.key)) keys.push(s.key);
  for (const j of spec.settings?.places || []) if (!keys.includes(j)) keys.push(j);
  return (k) => {
    const i = keys.indexOf(k);
    return i >= 0 && i < SERIES.length ? SERIES[i] : 'var(--muted)';
  };
}

// Regular grid: tiles span 1x1, 2x1, 1x2, 2x2, 4x1, 4x2 cells (server sets t.span from relevance and content).
// Pack in order, first fit from the top, then widen tiles into any cells left empty to their right.
const SIZE_SPAN = { S: [1, 1], M: [2, 1], L: [2, 2], W: [4, 1] };
function gridCols(el) {
  const w = el.clientWidth || innerWidth;
  return w >= 900 ? 4 : w >= 560 ? 2 : 1;
}
function packGrid(tiles, cols) {
  const occ = [];
  const free = (r, c, w, h) => {
    if (c + w > cols) return false;
    for (let y = r; y < r + h; y++) for (let x = c; x < c + w; x++) if (occ[y]?.[x]) return false;
    return true;
  };
  const mark = (r, c, w, h) => { for (let y = r; y < r + h; y++) { occ[y] ||= []; for (let x = c; x < c + w; x++) occ[y][x] = true; } };
  const placed = tiles.map((t) => {
    let [w, h] = t._expanded ? [cols, 3] : (t.span || SIZE_SPAN[t.size] || [2, 1]);
    if (cols < 4 && t.type === 'answer' && tiles.some((x) => x.type === 'keystat')) { w = cols - 1; h = Math.max(h, 2); }  // keep the key figure beside it
    w = Math.min(w, cols);
    for (let r = 0; ; r++) for (let c = 0; c < cols; c++) if (free(r, c, w, h)) { mark(r, c, w, h); return { t, r, c, w, h }; }
  });
  for (const p of placed) {  // fill holes: widen into empty cells on the right
    while (p.c + p.w < cols && Array.from({ length: p.h }, (_, i) => !occ[p.r + i]?.[p.c + p.w]).every(Boolean)) {
      for (let i = 0; i < p.h; i++) occ[p.r + i][p.c + p.w] = true;
      p.w++;
    }
  }
  const last = occ.length;  // then stretch tiles down into empty cells below them, up to the last row
  for (let changed = true; changed;) {
    changed = false;
    for (const p of placed) {
      const below = p.r + p.h;
      if (below >= last) continue;
      if (Array.from({ length: p.w }, (_, i) => !occ[below]?.[p.c + i]).every(Boolean)) {
        occ[below] ||= [];
        for (let i = 0; i < p.w; i++) occ[below][p.c + i] = true;
        p.h++; changed = true;
      }
    }
  }
  return placed;
}

// redrawing a tool replaces its controls; put keyboard focus back on the same control afterwards, so a slider or
// button press doesn't drop the person back to the top of the page (WCAG 2.4.3)
const FOCUS_KEYS = ['data-n', 'data-g', 'data-mode', 'data-act', 'data-pop', 'data-move', 'data-preset', 'data-set', 'data-key', 'data-reset', 'id', 'aria-label'];
function focusKey(root, elx) {
  if (!elx || !root.contains(elx)) return null;
  for (const k of FOCUS_KEYS) if (elx.hasAttribute(k)) return { k, v: elx.getAttribute(k), tag: elx.tagName };
  return { i: [...root.querySelectorAll('button, input, select, [tabindex="0"]')].indexOf(elx) };
}
function keepFocus(root, redraw) {
  const key = focusKey(root, document.activeElement);
  redraw();
  if (!key) return;
  const target = key.k ? [...root.querySelectorAll(`${key.tag}[${key.k}]`)].find((e) => e.getAttribute(key.k) === key.v)
    : root.querySelectorAll('button, input, select, [tabindex="0"]')[key.i];
  target?.focus({ preventScroll: true });
}

function renderBento(spec, measured = false) {
  const bento = $('bento');
  bento.innerHTML = '';
  const color = colorMap(spec);
  const cols = gridCols(bento);
  bento.dataset.cols = cols;
  const solo = document.body.dataset.solo;
  if (solo && params.get('guess') !== '1') spec._guessed = spec._guessed || 'skipped';  // the gallery shows each tool, not the guess-first state
  const shown = solo ? spec.tiles.filter((t) => t.type === solo) : spec.tiles;
  const placed = cols > 1 ? packGrid(shown, cols) : shown.map((t) => ({ t }));
  if (cols > 1) placed.sort((a, b) => a.r - b.r || a.c - b.c);  // keyboard and screen-reader order follows the grid
  for (const { t, r, c, w, h } of placed) {
    const tile = document.createElement('article');
    tile.className = `tile tile--${t._expanded ? 'X' : t.size}${t.hero ? ' tile--hero' : ''}`;
    tile.dataset.type = t.type;
    tile.setAttribute('aria-label', t.title);
    if (cols > 1) {
      tile.style.gridColumn = `${c + 1} / span ${w}`;
      tile.style.gridRow = `${r + 1} / span ${h}`;
    }
    const ctx = { color, ask, addPlace, spec, log: logEvent, noteGuess, noteExplored, noteDid,
      addView: (tile) => ask(lastPrompt, [tile], { keep: true, reveal: tile }), refine, rerenderAll: () => keepFocus(bento, () => renderBento(spec)), rerender: () => keepFocus(tile, () => drawTile(tile, t, ctx)) };
    drawTile(tile, t, ctx);
    bento.append(tile);
  }

}


const ICONS = {
  why: '<svg width="16" height="16" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.5"><circle cx="8" cy="8" r="6.5"/><path d="M6.3 6.2a1.8 1.8 0 1 1 2.5 1.7c-.5.2-.8.6-.8 1.1v.4"/><circle cx="8" cy="11.6" r=".6" fill="currentColor" stroke="none"/></svg>',
  menu: '<svg width="16" height="16" viewBox="0 0 16 16" fill="currentColor"><circle cx="3" cy="8" r="1.4"/><circle cx="8" cy="8" r="1.4"/><circle cx="13" cy="8" r="1.4"/></svg>',
  expand: '<svg width="16" height="16" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round"><path d="M9.5 2.5h4v4M6.5 13.5h-4v-4M13.5 2.5 9 7M2.5 13.5 7 9"/></svg>',
  shrink: '<svg width="16" height="16" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round"><path d="M13.5 6.5h-4v-4M2.5 9.5h4v4M9.5 6.5 14 2M6.5 9.5 2 14"/></svg>',
  csv: '<svg width="16" height="16" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"><path d="M8 2.5v8M4.5 7.5 8 11l3.5-3.5M3 13.5h10"/></svg>',
  pin: '<svg width="16" height="16" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linejoin="round"><path d="M6 2.5h4l-.6 4 2.6 2.5H4l2.6-2.5zM8 9v4.5"/></svg>',
  close: '<svg width="16" height="16" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round"><path d="M4 4l8 8M12 4l-8 8"/></svg>',
};

// long rank lists show the first 15 (plus highlighted rows) and a button for the rest, instead of a scroll box
function shortenLists(body, t) {
  body.querySelectorAll('.ranks').forEach((list, i) => {
    list.style.maxHeight = 'none';
    const n = list.children.length;
    if (n <= 15) return;
    const open = (t._open ||= {})[i];
    list.classList.toggle('is-short', !open);
    const b = document.createElement('button');
    b.type = 'button'; b.className = 'chip chip--ghost show-all';
    b.textContent = open ? 'Show fewer' : `Show all ${n}`;
    b.addEventListener('click', () => { t._open[i] = !open; renderBento(current); });
    list.after(b);
  });
}

// a plain-language description of what a chart shows, for screen readers (charts are images otherwise)
function describeTile(t) {
  const p = t.props || {}, u = t.unit === '%' ? '%' : '';
  const v = (x) => (x === null || x === undefined ? 'no data' : `${Math.round(x)}${u}`);
  try {
    if (t.type === 'trend' && p.series) {
      return p.series.filter((s) => s.points.length).map((s) => {
        const a = s.points[0], b = s.points.at(-1);
        const dir = b.value > a.value ? 'rise' : b.value < a.value ? 'decline' : 'change';
        const sig = ['higher', 'lower'].includes(a.latest_vs) ? `, a measurable ${dir}` : a.latest_vs === 'ns' ? ', not a measurable change' : '';
        return `${s.label}: ${v(a.value)} in ${a.year}, ${v(b.value)} in ${b.year}${sig}.`;
      }).join(' ');
    }
    if (t.type === 'map' && p.states) {
      const st = p.states.filter((x) => x.value !== null).sort((a, b) => b.value - a.value);
      return st.length ? `${st.length} states and jurisdictions in ${p.year}. Highest: ${st.slice(0, 3).map((x) => `${x.label} ${v(x.value)}`).join(', ')}. Lowest: ${st.slice(-3).map((x) => `${x.label} ${v(x.value)}`).join(', ')}.${p.national ? ` U.S. public schools: ${v(p.national)}.` : ''}` : '';
    }
    if (t.type === 'distribution' && p.places) {
      return p.places.map((pl) => {
        const a = pl.points[0], b = pl.points.at(-1);
        return `${pl.label}: ${p.percentiles.map((pc) => `${pc.replace('p', '')}th percentile ${v(a[pc])} in ${a.year}, ${v(b[pc])} in ${b.year}`).join('; ')}.`;
      }).join(' ');
    }
    if (t.type === 'levels' && p.rows) {
      return p.rows.map((r) => `${r.label}, ${p.year}: below Basic ${Math.round(r.below)}%, Basic ${Math.round(r.basic)}%, Proficient ${Math.round(r.proficient)}%, Advanced ${Math.round(r.advanced)}%.`).join(' ');
    }
    if (t.type === 'gap' && p.points) {
      const pts = p.points.filter((x) => x.gap !== null && x.gap !== undefined), a = pts[0], b = pts.at(-1);
      return a && b ? `Gap between ${p.a.label} and ${p.b.label}: ${Math.abs(Math.round(a.gap))}${u ? ' percentage' : ''} points in ${a.year}, ${Math.abs(Math.round(b.gap))} in ${b.year}.` : '';
    }
  } catch { /* a description is a bonus; never break the tile */ }
  return '';
}

function drawTile(tile, t, ctx) {
  const hasMenu = Object.keys(t.presets).length > 1 || Object.keys(t.toggles || {}).length;
  // the version's name under the title, unless it only repeats the title ("Gap over time / Gap over time")
  const vn = Object.keys(t.presets).length > 1 && !['answer', 'keystat'].includes(t.type) ? viewName(t, t.preset) : '';
  const sub = vn && vn.toLowerCase() !== String(t.title).toLowerCase() ? `<span class="tile-sub">${esc(vn)}</span>` : '';
  const csv = tileCsv(t);
  const canRemove = !['answer'].includes(t.type);
  const canPin = ctx.spec?.supports_mode !== 'classic' && !['answer', 'keystat', 'followups', 'grow', 'supports'].includes(t.type);
  const canExpand = !['answer', 'followups', 'methods', 'keystat'].includes(t.type);
  tile.className = `tile tile--${t._expanded ? 'X' : t.size}${t.hero ? ' tile--hero' : ''}`;
  tile.innerHTML = `
    <div class="tile-head">
      <h2 class="tile-title">${esc(t.title)}${sub}</h2>
      <div class="tile-actions">
        <span class="more-actions">
          ${csv ? `<button type="button" class="icon-btn" data-act="csv" aria-label="Download data as CSV" title="Download CSV">${ICONS.csv}</button>` : ''}
          ${canExpand ? `<button type="button" class="icon-btn" data-act="expand" aria-label="${t._expanded ? 'Restore size' : 'Expand'}" title="${t._expanded ? 'Restore size' : 'Expand'}">${t._expanded ? ICONS.shrink : ICONS.expand}</button>` : ''}
          ${canPin ? `<button type="button" class="icon-btn${pins.includes(t.type) ? ' is-on' : ''}" data-act="pin" aria-pressed="${pins.includes(t.type)}" aria-label="${pins.includes(t.type) ? 'Unpin' : 'Pin'} this view for the session" title="${pins.includes(t.type) ? 'Unpin' : 'Keep this view in every answer this session'}">${ICONS.pin}</button>` : ''}
          ${canRemove ? `<button type="button" class="icon-btn" data-act="remove" aria-label="Remove tile" title="Remove tile">${ICONS.close}</button>` : ''}
        </span>
        <button type="button" class="icon-btn" data-pop="why" aria-label="Why this tile?" aria-expanded="false" title="Why this tile?">${ICONS.why}</button>
        ${hasMenu ? `<button type="button" class="icon-btn" data-pop="menu" aria-label="Change view" aria-expanded="false" title="Change view">${ICONS.menu}</button>` : ''}
      </div>
    </div>
    <div class="tile-body"></div>`;
  const body = tile.querySelector('.tile-body');
  try {
    if (guessPending(ctx.spec) && GUESS_HIDES.includes(t.type)) {
      body.append(Object.assign(document.createElement('p'), { className: 'guess-hidden', textContent: 'Hidden until you make a guess in Key figure.' }));
      const b = Object.assign(document.createElement('button'), { type: 'button', className: 'chip', textContent: 'Just show me' });
      b.addEventListener('click', () => { ctx.spec._guessed = 'skipped'; logEvent('guess', { guess: 'skipped' }); ctx.rerenderAll(); });
      body.append(b);
    } else RENDERERS[t.type]?.(body, t, ctx);
    shortenLists(body, t);
    scrollCues(body);
    if (SOURCE_TILES.includes(t.type) && ctx.spec?.supports_mode !== 'classic' && !(guessPending(ctx.spec) && GUESS_HIDES.includes(t.type))) {
      body.append(Object.assign(document.createElement('p'), { className: 'tile-source', textContent: sourceLine(ctx.spec, t) }));
    }
    if ((NUMBERS_TILES.includes(t.type) || NUMBERS_VERSIONS.includes(t.preset)) && !(guessPending(ctx.spec) && GUESS_HIDES.includes(t.type))) body.append(numbersTable(t));
    const desc = describeTile(t);
    if (desc) {
      const d = document.createElement('p');
      d.className = 'sr-only'; d.id = `desc-${t.id}`; d.textContent = desc;
      body.append(d);
      tile.setAttribute('aria-describedby', d.id);
    }
  } catch (err) {
    console.error(err);
    body.textContent = 'Could not draw this tile.';
  }
  if (t.guide) body.prepend(Object.assign(document.createElement('p'), { className: 'tool-guide', textContent: t.guide }));
  else if (t.guide_folded) {  // a folded guide: one tap to reopen, never removed
    const d = document.createElement('details');
    d.className = 'tool-guide tool-guide--folded';
    d.innerHTML = `<summary>How to read this</summary><p>${esc(t.guide_folded)}</p>`;
    body.prepend(d);
  }
  if (t.worry) {
    // the worry question carries the view that answers it, when this tool has one (and it isn't on screen already)
    const wq = Object.assign(document.createElement('p'), { className: 'worry', textContent: `Worth asking: ${t.worry} ` });
    const wv = WORRY_VIEW[t.type];
    if (wv && t.presets[wv.preset] && t.preset !== wv.preset) {
      const b = Object.assign(document.createElement('button'), { type: 'button', className: 'chip chip--move', textContent: wv.label });
      b.dataset.preset = wv.preset;
      b.addEventListener('click', () => { logEvent('followup_click', { followup: `worry:${wv.preset}`, tile: t.type }); t._prev = t.preset; t.preset = wv.preset; ctx.rerender(); });
      wq.append(b);
    }
    body.prepend(wq);
  }
  const offered = new Set();
  for (const f of (t.checks || {})[t.preset] || []) {
    // chart checks (server/checks.py): the drawn chart's message does not survive a redraw within its margins
    // of error; an orienting note plus alternative views of the same uncertainty
    const note = document.createElement('div');
    note.className = 'check-note';
    note.append(Object.assign(document.createElement('p'), { textContent: f.cue }));
    if (f.offers?.length) {
      const row = document.createElement('div');
      row.className = 'moves';
      row.append(Object.assign(document.createElement('span'), { className: 'moves-k', textContent: 'Try' }));   // one label for every row of suggestions
      for (const o of f.offers) {
        const on = (o.action === 'toggle' && t.toggles?.[o.toggle]) || (o.action === 'zero' && t._ui?.zero) || (o.action === 'preset' && t.preset === o.preset);
        const b = Object.assign(document.createElement('button'), { type: 'button', className: `chip chip--move${on ? ' is-on' : ''}`, title: o.why || '' });
        b.textContent = o.label; offered.add(o.label);
        if (o.action === 'view') b.classList.add('chip--opens');
        else if (o.action !== 'refine') b.setAttribute('aria-pressed', String(!!on));
        b.addEventListener('click', () => {
          logEvent('followup_click', { followup: `check:${f.id}:${o.action}:${o.toggle || o.preset || o.tile || ''}`, tile: t.type });
          if (o.action === 'toggle') { t.toggles[o.toggle] = !t.toggles[o.toggle]; if (BAND_TOGGLES.includes(o.toggle)) noteDid('band', t.type); }
          else if (o.action === 'zero') { (t._ui ||= {}).zero = !t._ui.zero; }
          else if (o.action === 'preset') { t._prev = t.preset === o.preset ? t._prev : t.preset; t.preset = t.preset === o.preset ? (t._prev || o.preset) : o.preset; }
          else if (o.action === 'view') { ask(lastPrompt, [o.tile], { keep: true, reveal: o.tile }); return; }
          ctx.rerender();
        });
        row.append(b);
      }
      opensKey(row);
      note.append(row);
    }
    body.append(note);
  }
  // a move to another tool's version: switch it in place when that tool is on screen, open it otherwise; never offer a
  // version the tool on screen doesn't have (its data was missing) or is already showing
  const target = (mv) => ctx.spec?.tiles?.find((x) => !x.offered && x.type === tileType(mv.tile));
  const moves = (t.moves || []).filter((mv) => !offered.has(mv.label)
    && (mv.action !== 'preset' || !target(mv) || (target(mv).presets[mv.preset] && target(mv).preset !== mv.preset))
    && (mv.action !== 'view' || !target(mv)));   // a tool already on screen isn't offered again   // a suggestion already offered above isn't repeated
  if (moves.length) {
    // data moves inside the tool: one tap transforms it or opens the tool for a related dynamic
    const row = document.createElement('div');
    row.className = 'moves';
    row.append(Object.assign(document.createElement('span'), { className: 'moves-k', textContent: 'Try' }));
    for (const mv of moves) {
      const on = mv.action === 'toggle' && t.toggles?.[mv.toggle];
      const b = Object.assign(document.createElement('button'), { type: 'button', className: `chip chip--move${on ? ' is-on' : ''}`, title: mv.why || '' });
      b.textContent = mv.label;
      // a toggle shows whether it is on; a move that opens another tool carries the same "+" as "Add a view"
      if (mv.action === 'toggle') b.setAttribute('aria-pressed', String(!!on));
      else if (mv.action === 'view' || (mv.action === 'preset' && !target(mv))) b.classList.add('chip--opens');
      b.addEventListener('click', () => {
        logEvent('followup_click', { followup: `move:${mv.action}:${mv.toggle || mv.tile || Object.keys(mv.change || {}).join(',')}`, tile: t.type });
        if (mv.action === 'toggle') { t.toggles[mv.toggle] = !t.toggles[mv.toggle]; if (BAND_TOGGLES.includes(mv.toggle)) noteDid('band', t.type); ctx.rerender(); }
        else if (mv.action === 'view') ask(lastPrompt, [mv.tile], { keep: true, reveal: mv.tile });
        else if (mv.action === 'refine') refine(mv.change);
        else if (mv.action === 'preset') {
          const x = target(mv);
          if (x) { x._prev = x.preset; x.preset = mv.preset; ctx.rerenderAll(); revealTile(x.type); }
          else ask(lastPrompt, [`${mv.tile}:${mv.preset}`], { keep: true, reveal: mv.tile });
        }
      });
      row.append(b);
    }
    opensKey(row);
    body.append(row);
  }
  const hidden = guessPending(ctx.spec) && GUESS_HIDES.includes(t.type);
  if (SUPPORTS_INLINE(t) && t.supports.length && !hidden) {
    const wrap = document.createElement('div');
    wrap.className = 'supports';
    for (const c of t.supports) {
      const b = document.createElement('button');
      b.type = 'button'; b.className = `support${c.seen ? ' support--seen' : ''}`; b.setAttribute('aria-expanded', String(!!c.lead));
      b.innerHTML = c.lead ? `${esc(c.title)}<span class="support-text">${esc(c.text)}</span>` : esc(c.title) + (c.seen ? ' <span class="seen-tag">seen</span>' : '');
      b.addEventListener('click', () => {
        const open = b.getAttribute('aria-expanded') === 'true';
        if (!open) { logEvent('card_open', { card: c.id, tile: t.type }); if (!c.lead) noteOpened(c.id); }
        b.setAttribute('aria-expanded', String(!open));
        b.innerHTML = open ? esc(c.title) : `${esc(c.title)}<span class="support-text">${esc(c.text)}</span>`;
      });
      wrap.append(b);
    }
    body.append(wrap);
  }
  // (a tile with nothing to flag says nothing: "No special cautions" read as a guarantee the data checks can't give)
  tile.querySelector('[data-pop="why"]').addEventListener('click', (e) => openPopover(e.currentTarget, whyHtml(t)));
  const menuBtn = tile.querySelector('[data-pop="menu"]');
  if (menuBtn) menuBtn.addEventListener('click', (e) => openPopover(e.currentTarget, menuHtml(t), (pop) => {
    pop.querySelectorAll('[data-preset]').forEach((b) => b.addEventListener('click', () => { t.preset = b.dataset.preset; closePopover(true); ctx.rerender(); }));
    // arrow keys move between versions, as in any radio group
    pop.querySelector('[role="radiogroup"]')?.addEventListener('keydown', (e) => {
      const opts = [...pop.querySelectorAll('[role="radio"]')], i = opts.indexOf(document.activeElement);
      if (i < 0 || !['ArrowDown', 'ArrowUp'].includes(e.key)) return;
      e.preventDefault(); opts[(i + (e.key === 'ArrowDown' ? 1 : opts.length - 1)) % opts.length].focus();
    });
    pop.querySelectorAll('[data-toggle]').forEach((c) => c.addEventListener('change', () => { t.toggles[c.dataset.toggle] = c.checked; if (BAND_TOGGLES.includes(c.dataset.toggle)) noteDid('band', t.type); ctx.rerender(); }));
  }));
  tile.querySelector('[data-act="csv"]')?.addEventListener('click', () => {
    const blob = new Blob([csv], { type: 'text/csv' });
    const a = document.createElement('a');
    a.href = URL.createObjectURL(blob);
    a.download = `naep-${t.type}-${(lastPrompt.toLowerCase().match(/[a-z0-9]+/g) || []).slice(0, 6).join('-')}.csv`;
    a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 1000);
  });
  tile.querySelector('[data-act="pin"]')?.addEventListener('click', () => { togglePin(t.type); ctx.rerender(); });
  tile.querySelector('[data-act="expand"]')?.addEventListener('click', () => {
    t._expanded = !t._expanded;
    renderBento(current);  // repack the grid around the new size
    $('bento').querySelector(`[data-type="${t.type}"]`)?.scrollIntoView({ block: 'nearest', behavior: 'smooth' });
  });
  tile.querySelector('[data-act="remove"]')?.addEventListener('click', () => {
    const spec = current;
    const i = spec.tiles.indexOf(t);
    spec.tiles.splice(i, 1);
    spec._removed = [...(spec._removed || []), t.id];
    spec._removedTiles = { ...(spec._removedTiles || {}), [t.id]: t };
    spec._removedIndex = { ...(spec._removedIndex || {}), [t.id]: i };
    spec._removedTitles = { ...(spec._removedTitles || {}), [t.id]: t.title };
    renderUnderstood(spec); renderBento(spec);
  });
}

function pct(p) { return `${Math.round((p ?? 0) * 100)}%`; }

function whyHtml(t) {
  const w = t.why;
  let s = `<h4>Why this tile</h4>`;
  if (w.asked) s += `<div>Model relevance for “${esc(w.asked)}”</div><div class="meter"><i style="width:${pct(w.p)}"></i></div><div><b>${pct(w.p)}</b> (shown at 50% or more)</div>`;
  if (w.rules?.length) s += `<ul class="why-rules">${w.rules.map((r) => `<li>${esc(r)}</li>`).join('')}</ul>`;
  if (w.preset_probabilities) {
    s += `<hr><h4>View chosen</h4>` + Object.entries(w.preset_probabilities).sort((a, b) => b[1] - a[1])
      .map(([k, p]) => `<div style="display:flex;gap:8px"><span style="width:110px">${esc(viewName(t, k))}${k === t.preset ? ' ✓' : ''}</span><span class="meter" style="flex:1;margin:7px 0"><i style="width:${pct(p)}"></i></span><span style="width:36px;text-align:right">${pct(p)}</span></div>`).join('');
  }
  if (t.supports?.length) s += `<hr><h4>Interpretive supports added</h4><div>${t.supports.map((c) => esc(c.title)).join(' · ')}</div>`;
  return s;
}

// the public name of a version ("Dots with margins"), not its internal key; the model's scores stay in the trace
const viewName = (t, k) => t.views?.[k]?.[0] || k.replace(/_/g, ' ');
function menuHtml(t) {
  let s = '';
  if (Object.keys(t.presets).length > 1) {
    s += `<h4 id="view-h">View</h4><div role="radiogroup" aria-labelledby="view-h">` + Object.entries(t.presets).map(([k, d]) => `<button type="button" class="opt" role="radio" aria-checked="${k === t.preset}" tabindex="${k === t.preset ? 0 : -1}" data-preset="${k}">
      <span><span class="t">${esc(viewName(t, k))}</span><span class="d">${esc(t.views?.[k]?.[1] || d)}</span></span></button>`).join('') + '</div>';
  }
  const toggles = Object.keys(t.toggles || {});
  if (toggles.length) {
    s += `<hr><h4>Options</h4>` + toggles.map((k) => `<label class="toggle"><input type="checkbox" data-toggle="${k}" ${t.toggles[k] ? 'checked' : ''}> ${esc(TOGGLE_LABELS[k] || k)}</label>`).join('');
  }
  return s;
}

function openPopover(anchor, html, wire) {
  const pop = $('popover');
  if (!pop.hidden && pop._anchor === anchor) { closePopover(); return; }
  closePopover();
  pop.innerHTML = html;
  pop.hidden = false;
  pop._anchor = anchor;
  anchor.setAttribute('aria-expanded', 'true');
  const r = anchor.getBoundingClientRect();
  const w = pop.offsetWidth;
  const alignLeft = r.left < innerWidth / 2;
  const left = alignLeft ? scrollX + r.left : scrollX + r.right - w;
  pop.style.left = `${Math.max(16, Math.min(left, scrollX + innerWidth - w - 16))}px`;
  pop.style.top = `${scrollY + r.bottom + 6}px`;
  wire?.(pop);
  pop.setAttribute('aria-label', anchor.getAttribute('aria-label') || 'Options');
  (pop.querySelector('[aria-checked="true"]') || pop.querySelector('button, select, input'))?.focus({ preventScroll: true });
}
function closePopover(refocus = false) {
  const pop = $('popover');
  const anchor = pop._anchor;
  if (anchor) anchor.setAttribute('aria-expanded', 'false');
  pop.hidden = true; pop._anchor = null;
  if (refocus && anchor && document.contains(anchor)) anchor.focus({ preventScroll: true });
}

// ------------------------------------------------------------------ engine comparison
function renderCompare() {
  const box = $('compare');
  if (!compareResult) { box.hidden = true; return; }
  const c = compareResult;
  const [ea, eb] = c.engines;
  const label = (e) => c.specs[e].trace.engine.replace(/ @ .*/, '');
  const show = (v) => (v === true ? '✓' : v === false ? '—' : Array.isArray(v) ? v.join(', ') : String(v));
  const diffs = c.rows.filter((r) => !r.agree);
  const rowsHtml = (rows) => rows.map((r) => `<tr class="${r.agree ? '' : 'diff'}"><td class="g">${esc(r.group)}</td><td>${esc(r.decision)}</td><td>${esc(show(r.a))}</td><td>${esc(show(r.b))}</td></tr>`).join('');
  box.hidden = false;
  box.innerHTML = `
    <div class="cmp-head">
      <div><b>${esc(label(ea))}</b> vs <b>${esc(label(eb))}</b> agree on <b>${Math.round(c.agreement * 100)}%</b> of ${c.questions} decisions
        <span class="muted">· mean yes/no gap ${c.mean_noul_gap.toFixed(2)} · ${esc(label(ea))} ${c.ms[ea]} ms · ${esc(label(eb))} ${c.ms[eb]} ms</span></div>
      <div class="seg" role="tablist" aria-label="Which engine's bento to show">
        ${c.engines.map((e) => `<button type="button" role="tab" aria-selected="${e === viewEngine}" data-view="${e}">Show ${esc(label(e))}'s bento</button>`).join('')}
      </div>
    </div>
    ${diffs.length ? `<table class="cmp"><thead><tr><th></th><th>Where they differ</th><th>${esc(label(ea))}</th><th>${esc(label(eb))}</th></tr></thead><tbody>${rowsHtml(diffs)}</tbody></table>` : '<p>They made the same visible choices.</p>'}
    <details><summary>All visible decisions (${c.rows.length})</summary><table class="cmp"><tbody>${rowsHtml(c.rows)}</tbody></table></details>`;
  box.querySelectorAll('[data-view]').forEach((b) => b.addEventListener('click', () => {
    viewEngine = b.dataset.view;
    current = c.specs[viewEngine];
    render(current);
  }));
}

// ------------------------------------------------------------------ trace
function renderTrace(spec) {
  const t = spec.trace;
  const row = (k, a) => {
    const v = typeof a.value === 'number' ? a.value.toFixed(2) : esc(a.value);
    const p = a.p ?? (typeof a.value === 'number' ? a.value : null);
    return `<tr><td><code>${esc(k)}</code></td><td><span class="pbar"><i style="width:${pct(p)}"></i></span>${v}</td></tr>`;
  };
  const groups = { Settings: [], Tiles: [], Views: [], Supports: [], Links: [], 'Follow-ups': [] };
  for (const [k, a] of Object.entries(t.answers)) {
    const g = k.startsWith('tile:') ? 'Tiles' : k.startsWith('preset:') || k.startsWith('toggle:') ? 'Views' : k.startsWith('support:') ? 'Supports'
      : k.startsWith('link:') ? 'Links' : k.startsWith('followup:') ? 'Follow-ups' : 'Settings';
    groups[g].push([k, a]);
  }
  $('trace-body').innerHTML = `
    <div class="timing">
      <span>Engine <b>${esc(t.engine)}</b></span>
      <span>Questions asked <b>${t.questions}</b></span>
      <span>Decide <b>${t.decide_ms} ms</b></span>
      <span>NAEP fetch <b>${t.fetch_ms} ms</b></span>
      <span>Total <b>${t.total_ms} ms</b></span>
    </div>
    <p><b>Found in the text:</b> places ${t.grounding.places.join(', ') || 'none'}; grades ${t.grounding.grades.join(', ') || 'none'}; years ${t.grounding.years.join(', ') || 'none'}.</p>
    ${t.rules.length ? `<p><b>Rules applied:</b></p><ul class="why-rules">${t.rules.map((r) => `<li>${esc(r)}</li>`).join('')}</ul>` : ''}
    <div class="cols">${Object.entries(groups).filter(([, v]) => v.length).map(([g, v]) => `
      <div><h4 style="margin:12px 0 6px">${g}</h4><table><tbody>${v.sort((a, b) => (b[1].p ?? b[1].value ?? 0) - (a[1].p ?? a[1].value ?? 0)).map(([k, a]) => row(k, a)).join('')}</tbody></table></div>`).join('')}
    </div>`;
}
