// Probabilistic views and simulations for advanced users.
//
// Model: NAEP estimates are approximately normal with the standard errors the
// NAEP Data Service reports. With a flat prior, the posterior for each true
// value is Normal(estimate, SE^2). Pairwise and rank probabilities treat
// samples as independent (true across states, districts and years; only
// approximate for overlapping groups such as a district and large cities).
import { el, fmt, showTip, hideTip } from './charts.js';
import { samplesizeView } from './versions.js';

// one quiet announcer for results that change (index.html #announcer), instead of re-reading the whole grid
export function announce(text) { const a = document.getElementById('announcer'); if (!a) return; a.textContent = ''; setTimeout(() => { a.textContent = text; }, 60); }

const h = (html) => { const t = document.createElement('template'); t.innerHTML = html.trim(); return t.content; };
const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));

// ------------------------------------------------------------------ math
export function erf(x) {  // Abramowitz-Stegun 7.1.26
  const s = Math.sign(x); x = Math.abs(x);
  const t = 1 / (1 + 0.3275911 * x);
  const y = 1 - (((((1.061405429 * t - 1.453152027) * t) + 1.421413741) * t - 0.284496736) * t + 0.254829592) * t * Math.exp(-x * x);
  return s * y;
}
export const Phi = (z) => 0.5 * (1 + erf(z / Math.SQRT2));
const pdf = (x, m, s) => Math.exp(-0.5 * ((x - m) / s) ** 2) / (s * Math.sqrt(2 * Math.PI));
export const pGreater = (a, b) => Phi((a.est - b.est) / Math.sqrt(a.se ** 2 + b.se ** 2));
function rng(seed) {  // mulberry32: reproducible draws
  let a = seed >>> 0;
  return () => { a |= 0; a = (a + 0x6d2b79f5) | 0; let t = Math.imul(a ^ (a >>> 15), 1 | a); t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t; return ((t ^ (t >>> 14)) >>> 0) / 4294967296; };
}
function normal(r) { let u = 0, v = 0; while (u === 0) u = r(); while (v === 0) v = r(); return Math.sqrt(-2 * Math.log(u)) * Math.cos(2 * Math.PI * v); }
const pctStr = (p) => (p > 0.999 ? '>99.9%' : p < 0.001 ? '<0.1%' : `${(p * 100).toFixed(p > 0.99 || p < 0.01 ? 1 : 0)}%`);
const usable = (xs) => xs.filter((x) => x.est != null && x.se);
// a probability in words, for readers below the advanced level; the number stays beside it at the standard level
function likely(q) {
  const a = Math.max(q, 1 - q);
  const w = a >= 0.99 ? 'almost certainly' : a >= 0.9 ? 'very likely' : a >= 0.75 ? 'likely' : a >= 0.6 ? 'somewhat likely' : null;
  return w;
}
function plainPair(a, b, q, depth) {
  const w = likely(q), num = depth === 'intro' ? '' : ` (${pctStr(q)})`;
  if (!w) return `<b>${esc(a)}</b> and <b>${esc(b)}</b> are about a toss-up: either could truly be higher${num}`;
  return q >= 0.5 ? `<b>${esc(a)}</b> is ${w} truly higher than <b>${esc(b)}</b>${num}` : `<b>${esc(a)}</b> is ${w} truly lower than <b>${esc(b)}</b>${depth === 'intro' ? '' : ` (${pctStr(1 - q)})`}`;
}

// ------------------------------------------------------------------ uncertainty tile
export function uncertainty(body, t, ctx) {
  const p = t.props;
  const items = usable([...p.items, ...(p.rivals || [])]);
  if (!items.length) { body.append(h('<p class="bar-note">Standard errors are not available for this selection.</p>')); return; }
  if (t.preset === 'probability') return probabilityView(body, t, items, ctx);
  if (t.preset === 'ranks') return ranksView(body, t, ctx);
  posteriorView(body, t, items, ctx);
}

function posteriorView(body, t, items, ctx) {
  const p = t.props;
  const host = document.createElement('div');
  host.className = 'chart';
  host.style.minHeight = '220px';
  body.append(host);
  requestAnimationFrame(() => {
    const W = Math.max(260, host.clientWidth), H = Math.max(200, host.clientHeight || 220);
    const M = { t: 10, r: 12, b: 26, l: 12 };
    const lo = Math.min(...items.map((i) => i.est - 4 * i.se)), hi = Math.max(...items.map((i) => i.est + 4 * i.se));
    const peak = Math.max(...items.map((i) => pdf(i.est, i.est, i.se)));
    const x = (v) => M.l + (v - lo) / (hi - lo) * (W - M.l - M.r);
    const y = (d) => H - M.b - d / peak * (H - M.t - M.b - ((p.rivals || []).length ? 40 : 14));
    const svg = el('svg', { viewBox: `0 0 ${W} ${H}`, role: 'img', 'aria-label': 'Posterior distributions' }, host);
    el('line', { x1: M.l, x2: W - M.r, y1: H - M.b, y2: H - M.b, stroke: 'var(--axis)' }, svg);
    const step = (hi - lo) > 40 ? 10 : (hi - lo) > 16 ? 5 : (hi - lo) > 6 ? 2 : 1;
    for (let v = Math.ceil(lo / step) * step; v <= hi; v += step) {
      const tx = el('text', { x: x(v), y: H - M.b + 15, 'text-anchor': 'middle' }, svg); tx.textContent = v;
    }
    const placed = [];   // label boxes already drawn, so close peaks don't print over each other
    const rivalKeys = new Set((p.rivals || []).map((r) => r.key));
    let ri = 0;
    for (const it of items) {
      const c = ctx.color(it.key);
      const dash = rivalKeys.has(it.key) ? ['', '5 3', '2 3'][ri++ % 3] : '';
      const pts = [];
      for (let k = 0; k <= 120; k++) { const v = it.est - 4 * it.se + k * (8 * it.se) / 120; pts.push([x(v), y(pdf(v, it.est, it.se))]); }
      const ci = pts.filter((_, k) => { const v = it.est - 4 * it.se + k * (8 * it.se) / 120; return Math.abs(v - it.est) <= 1.96 * it.se; });
      el('path', { d: `M${ci[0][0]},${H - M.b}` + ci.map(([a, b]) => `L${a},${b}`).join('') + `L${ci.at(-1)[0]},${H - M.b}Z`, fill: c, opacity: 0.16 }, svg);
      el('path', { d: pts.map(([a, b], k) => `${k ? 'L' : 'M'}${a.toFixed(1)},${b.toFixed(1)}`).join(''), fill: 'none', stroke: c, 'stroke-width': it.key === p.focus ? 2.5 : 2, ...(dash ? { 'stroke-dasharray': dash } : {}) }, svg);
      const txt = it.label.length > 16 ? `${it.label.slice(0, 15)}…` : it.label;
      const lx = x(it.est), half = txt.length * 3.4;
      let ly = y(pdf(it.est, it.est, it.se)) - 5;
      while (placed.some((b) => Math.abs(b.x - lx) < b.half + half + 4 && Math.abs(b.y - ly) < 13)) ly -= 13;
      placed.push({ x: lx, y: ly, half });
      const lab = el('text', { x: lx, y: Math.max(11, ly), 'text-anchor': 'middle', class: it.key === p.focus ? 'lbl-strong' : 'lbl-ink' }, svg);
      lab.textContent = txt;
    }
    const hit = el('rect', { x: M.l, y: M.t, width: W - M.l - M.r, height: H - M.t - M.b, fill: 'transparent' }, svg);
    hit.addEventListener('pointermove', (e) => {
      showTip(items.map((it) => `<div class="tt-row"><span><i class="sw" style="background:${ctx.color(it.key)}"></i>${esc(it.label)}</span><span>${it.est.toFixed(1)} [${(it.est - 1.96 * it.se).toFixed(1)}, ${(it.est + 1.96 * it.se).toFixed(1)}]</span></div>`).join('') + '<div style="opacity:.75">mean [95% credible interval]</div>', e.clientX, e.clientY);
    });
    hit.addEventListener('pointerleave', hideTip);
  });
  const focus = items.find((i) => i.key === p.focus) || items[0];
  const others = items.filter((i) => i !== focus);
  const expert = t.depth === 'expert';
  const lines = others.map((o) => `<li>${expert ? `P(${esc(focus.label)} &gt; ${esc(o.label)}) = <b>${pctStr(pGreater(focus, o))}</b>` : plainPair(focus.label, o.label, pGreater(focus, o), t.depth)}</li>`);
  if (p.asks_change && focus.ref_est != null && focus.ref_se && p.ref !== p.latest) {
    const pf = Phi((focus.ref_est - focus.est) / Math.sqrt(focus.se ** 2 + focus.ref_se ** 2));
    lines.unshift(`<li>${expert ? `P(${esc(focus.label)}'s true result fell since ${p.ref}) = <b>${pctStr(pf)}</b>`
      : `${esc(focus.label)}'s true result ${likely(pf) ? `${likely(pf)} ${pf >= 0.5 ? 'fell' : 'did not fall'}` : 'may or may not have fallen'} since ${p.ref}${t.depth === 'intro' ? '' : ` (${pctStr(pf)} chance it fell)`}`}</li>`);
  }
  const rv = (p.rivals || []).length ? ` The curves include the ${p.rivals.length} ${p.pool_kind} closest to ${esc(focus.label)}, its real rivals.` : '';
  body.append(h(`<ul class="prob-list">${lines.join('')}</ul>
    <div class="bar-note">${expert ? `${p.latest}. Curves: plausible true values given NAEP's sample (flat prior, normal approximation, NAEP standard errors). Shading: 95% credible interval.
    A one-sided probability as high as 95–97% can coexist with "not statistically significant": NAEP's tests are two-sided and include extra error sources, such as linking error across years.`
    : `${p.latest}. Each curve shows where a place's true score could plausibly be, given that NAEP tests a sample of students; the shaded middle holds 95% of it. Where curves overlap, the order could go either way.`}${rv}</div>`));
}

function probabilityView(body, t, items, ctx) {
  const p = t.props;
  const cell = (q) => {
    const d = Math.abs(q - 0.5) * 2;
    // shading stays light enough for dark text in both themes (WCAG 1.4.3)
    const bg = q >= 0.5 ? `color-mix(in srgb, var(--div-pos) ${Math.round(d * 50)}%, var(--surface))` : `color-mix(in srgb, var(--div-neg) ${Math.round(d * 50)}%, var(--surface))`;
    const w = expert ? '' : `<span class="pm-word">${likely(q) ? (q >= 0.5 ? likely(q) : `${likely(q)} not`) : 'toss-up'}</span>`;
    return `<td style="background:${bg}">${t.depth === 'intro' ? '' : pctStr(q)}${w}</td>`;
  };
  const expert = t.depth === 'expert';
  const head = items.map((i) => `<th scope="col">${esc(i.label)}</th>`).join('');
  const rows = items.map((a) => `<tr><th scope="row">${esc(a.label)}</th>${items.map((b) => (a === b ? '<td class="diag">—</td>' : cell(pGreater(a, b)))).join('')}</tr>`).join('');
  body.append(h(`<div class="table-wrap"><table class="pmatrix"><thead><tr><th scope="col">${expert ? 'P(row &gt; column)' : 'Is the row truly higher than the column?'}</th>${head}</tr></thead><tbody>${rows}</tbody></table></div>`));
  if (p.asks_change && p.ref !== p.latest) {
    const ch = items.filter((i) => i.ref_est != null && i.ref_se).map((i) => {
      const d = i.est - i.ref_est, sd = Math.sqrt(i.se ** 2 + i.ref_se ** 2);
      return `<li><i class="sw" style="background:${ctx.color(i.key)}"></i>${esc(i.label)}: ${d >= 0 ? '+' : ''}${d.toFixed(1)} since ${p.ref};
        P(rose) = <b>${pctStr(1 - Phi(-d / sd))}</b>, P(change &gt; 3 points either way) = <b>${pctStr(Phi((-3 - d) / sd) + 1 - Phi((3 - d) / sd))}</b></li>`;
    });
    if (ch.length) body.append(h(`<ul class="prob-list">${ch.join('')}</ul>`));
  }
  const rv = (p.rivals || []).length ? ` The table includes the ${p.rivals.length} ${p.pool_kind} closest to the place you asked about.` : '';
  body.append(h(`<div class="bar-note">${expert ? 'Probabilities from NAEP estimates and standard errors (flat prior, normal approximation, independent samples). Unlike a significance test, they say how likely each ordering is.'
    : 'How likely each place is truly higher than another, given that NAEP tests a sample of students. Unlike NAEP\'s yes-or-no test, this says how sure we can be.'}${rv}</div>`));
}

function ranksView(body, t, ctx) {
  const p = t.props;
  const pool = usable(p.pool);
  if (pool.length < 3) { body.append(h('<p class="bar-note">Rank simulation needs results for all states or districts; add the All states or Urban districts tile.</p>')); return; }
  const N = 2000, r = rng(20261124);
  const counts = pool.map(() => []);
  for (let s = 0; s < N; s++) {
    const draws = pool.map((x, i) => [x.est + x.se * normal(r), i]).sort((a, b) => b[0] - a[0]);
    draws.forEach(([, i], rank) => counts[i].push(rank + 1));
  }
  const stats = pool.map((x, i) => {
    const c = counts[i].sort((a, b) => a - b);
    return { ...x, med: c[Math.floor(N / 2)], lo: c[Math.floor(N * 0.05)], hi: c[Math.floor(N * 0.95)], p1: c.filter((v) => v === 1).length / N, top3: c.filter((v) => v <= 3).length / N };
  }).sort((a, b) => a.med - b.med || b.est - a.est);
  const hl = new Set([p.focus, ...p.items.map((i) => i.key)]);
  const n = pool.length, rowH = 15, W = 100;
  const intro = t.depth === 'intro';
  const shown = intro ? stats.filter((s, i) => hl.has(s.key) || i < 5) : stats;
  const rows = shown.map((s) => `<div class="rk-row ${hl.has(s.key) ? 'hl' : ''}" data-k="${s.key}"><span class="name">${esc(s.label)}</span>
    <div class="rk-track"><i class="rk-range" style="left:${((s.lo - 1) / (n - 1)) * W}%;width:${Math.max(1, ((s.hi - s.lo) / (n - 1)) * W)}%"></i><i class="rk-med" style="left:${((s.med - 1) / (n - 1)) * W}%"></i></div>
    <span class="rk-val">${s.lo === s.hi ? `#${s.med}` : `#${s.lo}–${s.hi}`}</span></div>`).join('');
  const top = [...stats].sort((a, b) => b.p1 - a.p1).slice(0, 3).filter((s) => s.p1 > 0);
  const mine = stats.filter((s) => hl.has(s.key) && s.key !== 'NP' && s.key !== 'NT' && s.key !== 'NL').slice(0, 2);
  if (intro) {
    body.append(h(`<p class="gap-head">${mine.length ? mine.map((s) => `<b style="font-size:15px">${esc(s.label)}</b> could rank ${s.lo === s.hi ? `#${s.med}` : `anywhere from #${s.lo} to #${s.hi}`}`).join(' · ')
      : `${top.map((s) => `<b style="font-size:15px">${esc(s.label)}</b>`).join(', ')} trade the top spot`} once you allow for which students were tested.</p>
      <div class="rk-axis"><span>#1</span><span>#${n}</span></div><div class="ranks">${rows}</div>
      <div class="bar-note">Showing the top 5 and the places in your question. Each bar is the range of ranks a place could plausibly have. A place spread over several ranks isn't firmly ranked; to tell whether two places differ, use NAEP's test.</div>`));
  } else body.append(h(`<p class="gap-head">${top.map((s) => `<b style="font-size:15px">${esc(s.label)}</b> ranks first in ${pctStr(s.p1)}`).join(' · ')} of ${N.toLocaleString()} simulations.</p>
    <div class="rk-axis"><span>#1</span><span>#${n}</span></div><div class="ranks" style="max-height:${Math.min(360, n * rowH + 10)}px">${rows}</div>
    <div class="bar-note">${p.latest}, ${p.pool_kind}. Bar: 90% interval of each rank across simulated draws from NAEP estimates and standard errors; tick: median rank.</div>`));
  body.querySelectorAll('.rk-row').forEach((row) => {
    const s = stats.find((x) => x.key === row.dataset.k);
    row.addEventListener('pointermove', (e) => showTip(`<b>${esc(s.label)}</b><div class="tt-row"><span>Estimate</span><span>${s.est.toFixed(1)} ± ${(1.96 * s.se).toFixed(1)}</span></div>
      <div class="tt-row"><span>Median rank</span><span>#${s.med}</span></div><div class="tt-row"><span>90% of draws</span><span>#${s.lo}–#${s.hi}</span></div>
      <div class="tt-row"><span>P(top 3)</span><span>${pctStr(s.top3)}</span></div>`, e.clientX, e.clientY));
    row.addEventListener('pointerleave', hideTip);
    if (ctx.addPlace) { row.addEventListener('click', () => { hideTip(); ctx.addPlace(s.key); }); clickable(row, `${s.label}, ranks ${s.lo === s.hi ? `#${s.med}` : `#${s.lo} to #${s.hi}`}. Add to the comparison`); }
  });
}

// ------------------------------------------------------------------ simulation tile
export function simulate(body, t, ctx) {
  if (t.preset === 'recovery') return recoveryView(body, t, ctx);
  if (t.preset === 'shrinkage') return shrinkageView(body, t, ctx);
  if (t.preset === 'samplesize' && t.props.lab) return samplesizeView(body, t, ctx);
  samplingView(body, t, ctx);
}

function samplingView(body, t, ctx) {
  const p = t.props;
  const items = usable(p.items);
  let A = items.find((i) => i.key === p.focus) || items[0], B = p.compare_years ? null : items.find((i) => i !== A);
  if (!A) { body.append(h('<p class="bar-note">No estimates with standard errors to simulate.</p>')); return; }
  if (!B && A.ref_est != null && A.ref_se) B = { key: `${A.key}-ref`, label: `${A.label} ${p.ref}`, est: A.ref_est, se: A.ref_se, ref: true };
  if (!B) { body.append(h('<p class="bar-note">Simulating needs two results to compare.</p>')); return; }
  const aLabel = B.ref ? `${A.label} ${p.latest}` : A.label;
  const st = (t._sim ||= { draws: [], seed: 7, mode: p.lineup ? 'lineup' : 'samples' });
  const tabs = h(`<div class="controls seg" role="group" aria-label="Simulator mode">
    <button type="button" class="chip ${st.mode === 'lineup' ? 'on' : 'chip--ghost'}" data-mode="lineup" aria-pressed="${st.mode === 'lineup'}">Spot the real one</button>
    <button type="button" class="chip ${st.mode === 'samples' ? 'on' : 'chip--ghost'}" data-mode="samples" aria-pressed="${st.mode === 'samples'}">Simulate samples</button></div>`);
  tabs.querySelectorAll('[data-mode]').forEach((b) => b.addEventListener('click', () => { st.mode = b.dataset.mode; ctx.rerender(); }));
  body.append(tabs);
  if (st.mode === 'lineup') return lineupView(body, t, ctx, A, B, aLabel);
  const r = rng(st.seed + st.draws.length * 101);
  // draws are kept as pairs of standard normal deviates, so a what-if true difference can redraw the same samples
  const add = (n) => { for (let i = 0; i < n; i++) st.draws.push([normal(r), normal(r)]); };
  const intro = t.depth === 'intro', expert = t.depth === 'expert';
  // count in the direction of the real difference ("came out lower in 17 of 20"), which is what the question is about
  const down = A.est < B.est, word = down ? 'lower than' : 'higher than';
  const obs = A.est - B.est, mag = intro || st.td === undefined ? Math.abs(obs) : st.td, td = (down ? -1 : 1) * mag;
  const whatIf = Math.abs(mag - Math.abs(obs)) > 0.05;
  const A2 = { ...A, est: B.est + td };   // A's true value under the what-if; equal to A when the slider is untouched
  const vals = st.draws.map(([za, zb]) => [A2.est + A.se * za, B.est + B.se * zb]);
  const n0 = intro ? 20 : 40;
  // predict, then check (Chance et al. 2004): a one-tap guess before the first draw; skipping it just draws
  if (!st.draws.length && !expert && st.guess === undefined) {
    const ask = h(`<div class="predict"><p class="gap-head">Before you draw: if NAEP tested ${n0} new samples of students, in how many would <b>${esc(aLabel)}</b> come out ${word} ${esc(B.label)}?</p>
      <div class="controls" role="group" aria-label="Your guess">
        <button type="button" class="chip" data-g="all">Almost all ${n0}</button><button type="button" class="chip" data-g="most">Most</button>
        <button type="button" class="chip" data-g="half">About half</button><button type="button" class="chip chip--ghost" data-g="skip">Just draw</button></div></div>`);
    ask.querySelectorAll('[data-g]').forEach((x) => x.addEventListener('click', () => { st.guess = x.dataset.g; add(n0); ctx.noteDid?.('samples', t.type); ctx.rerender(); }));
    body.append(ask);
    return;
  }
  if (!st.draws.length) { add(n0); vals.push(...st.draws.map(([za, zb]) => [A2.est + A.se * za, B.est + B.se * zb])); }
  const same = vals.filter(([a, b]) => (down ? a < b : a > b)).length, n = vals.length, flips = n - same;
  const buttons = intro
    ? '<button type="button" class="chip" data-n="20">Test 20 more samples</button>'
    : `<button type="button" class="chip" data-n="20">Draw 20 samples</button><button type="button" class="chip" data-n="200">Draw 200</button>${expert ? '<button type="button" class="chip" data-n="1000">Draw 1,000</button>' : ''}`;
  const ctr = h(`<div class="controls">${buttons}<button type="button" class="chip chip--ghost" data-reset>Start over</button>
    <span class="muted">${n} ${intro ? 'possible samples' : 'simulated samples'}</span></div>`);
  ctr.querySelectorAll('[data-n]').forEach((x) => x.addEventListener('click', () => { add(+x.dataset.n); ctx.noteDid?.('samples', t.type); ctx.rerender(); }));
  ctr.querySelector('[data-reset]').addEventListener('click', () => { st.draws = []; st.seed += 1; st.guess = undefined; ctx.rerender(); });
  body.append(ctr);
  if (!intro) {
    // what if the true difference were smaller, or zero? The same samples, redrawn around it (how often does the order flip?)
    const maxT = Math.max(6, Math.ceil(Math.abs(obs) * 1.5));
    const unitW = t.unit === '%' ? 'percentage points' : 'points';
    const wi = h(`<div class="controls rec-controls"><label>If the true difference were <input type="range" min="0" max="${maxT}" step="0.1" value="${mag.toFixed(1)}" aria-valuetext="${mag.toFixed(1)} ${unitW}"> <b>${mag.toFixed(1)}</b> ${unitW}</label>
      ${whatIf ? `<button type="button" class="chip chip--ghost" data-obs>Back to NAEP's estimate (${Math.abs(obs).toFixed(1)})</button>` : ''}</div>`);
    const inp = wi.querySelector('input');
    inp.addEventListener('input', (e) => { wi.querySelector('label b').textContent = (+e.target.value).toFixed(1); });
    inp.addEventListener('change', (e) => { st.td = +e.target.value; ctx.noteDid?.('samples', t.type); ctx.rerender(); });
    wi.querySelector('[data-obs]')?.addEventListener('click', () => { st.td = undefined; ctx.rerender(); });
    body.append(wi);
  }
  // a flip in fewer than about 1 sample in 40 is roughly where a two-sided test at the 5% level calls a difference
  // significant; NAEP's own test also counts linking error, so it has the final word
  const rare = flips / n < 0.025;
  const verdict = whatIf ? (mag < 0.05 ? `With no true difference, the order flips about half the time: that is what chance alone looks like.`
      : rare ? `At this size the order almost never flips.` : `At this size the order flips in ${flips} of ${n}: a difference this small is hard to tell from chance with samples like NAEP's.`)
    : rare ? `The order almost never flips, so NAEP's test would usually call this difference real.`
    : `The order flips in ${flips} of ${n}. When it flips in more than about 1 sample in 40, the difference could be chance.`;
  const guessed = { all: 'almost all', most: 'most', half: 'about half' }[st.guess];
  const lead = whatIf ? `If the true difference were ${mag.toFixed(1)}, ` : '';
  const head = intro
    ? `If NAEP had tested different students, <b style="font-size:17px">${esc(aLabel)}</b> would come out ${word} ${esc(B.label)} in <b style="font-size:17px">${same} of ${n}</b> samples.${guessed ? ` You guessed ${guessed}.` : ''} ${verdict}`
    : `${lead}<b style="font-size:17px">${esc(aLabel)}</b> ${whatIf ? 'would come' : 'came'} out ${word} ${esc(B.label)} in <b style="font-size:17px">${same} of ${n}</b> simulated samples (${Math.round(same / n * 100)}%).${guessed ? ` You guessed ${guessed}.` : ''}${expert ? ` Difference ${(A.est - B.est).toFixed(1)}, SE of difference ${Math.sqrt(A.se ** 2 + B.se ** 2).toFixed(2)}.` : ''} ${verdict}`;
  body.append(h(`<p class="gap-head">${head}</p>`));
  announce(`${aLabel} came out ${word} ${B.label} in ${same} of ${n} samples.`);
  const host = document.createElement('div');
  host.className = 'chart';
  host.style.minHeight = '180px';
  body.append(host);
  requestAnimationFrame(() => {
    const W = Math.max(260, host.clientWidth), H = 190, M = { t: 14, r: 14, b: 26, l: 110 };
    const all = vals.flat();
    const lo = Math.min(...all, A.est - 3 * A.se, B.est - 3 * B.se, A2.est - 3 * A.se), hi = Math.max(...all, A.est + 3 * A.se, B.est + 3 * B.se, A2.est + 3 * A.se);
    const x = (v) => M.l + (v - lo) / (hi - lo) * (W - M.l - M.r);
    const svg = el('svg', { viewBox: `0 0 ${W} ${H}`, role: 'img', 'aria-label': `Simulated samples: ${aLabel} came out ${word} ${B.label} in ${same} of ${n}` }, host);
    const rows = [[aLabel, 0, ctx.color(A.key), A2], [B.label, 1, B.ref ? 'var(--muted)' : ctx.color(B.key), B]];
    const rr = rng(99);
    for (const [label, idx, c, it] of rows) {
      const cy = M.t + 30 + idx * 62;
      const tx = el('text', { x: M.l - 10, y: cy + 4, 'text-anchor': 'end', class: 'lbl-ink' }, svg); tx.textContent = label.length > 16 ? `${label.slice(0, 15)}…` : label;
      el('line', { x1: x(it.est - 1.96 * it.se), x2: x(it.est + 1.96 * it.se), y1: cy + 22, y2: cy + 22, stroke: c, 'stroke-width': 3, 'stroke-linecap': 'round', opacity: 0.6 }, svg);
      for (const d of vals.slice(-400)) el('circle', { cx: x(d[idx]), cy: cy + (rr() - 0.5) * 22, r: 2.8, fill: c, opacity: 0.85 }, svg);
      el('line', { x1: x(it.est), x2: x(it.est), y1: cy - 14, y2: cy + 26, stroke: 'var(--ink)', 'stroke-width': 1.5 }, svg);
    }
    const step = (hi - lo) > 20 ? 5 : (hi - lo) > 8 ? 2 : 1;
    for (let v = Math.ceil(lo / step) * step; v <= hi; v += step) { const tx = el('text', { x: x(v), y: H - 8, 'text-anchor': 'middle' }, svg); tx.textContent = v; }
  });
  body.append(h(intro
    ? `<div class="bar-note">Each dot is one possible result had NAEP tested a different group of students. The black line is the actual result. Count how often the order flips: the rarer the flips, the more likely the difference is real.</div>`
    : `<div class="bar-note">Each dot is one simulated NAEP sample, assuming ${whatIf ? `a true difference of ${mag.toFixed(1)}` : "the true values equal today's estimates"}. Black line: ${whatIf ? 'the true value assumed' : 'estimate'}; colored bar: ${expert ? '±1.96 SE' : 'margin of error (95%)'}. Two clouds can overlap and the order still rarely flip; how often it flips is what NAEP's test measures.</div>`));
}

// The lineup (graphical inference: Buja et al. 2009; Wickham et al. 2010): the real result hidden among results drawn
// from a world with no change. If the learner can't pick it out, chance alone makes changes like it.
function lineupView(body, t, ctx, A, B, aLabel) {
  const p = t.props, st = t._sim, K = 6;
  if (!st.lineup) {
    const r = rng(st.seed * 31 + 5), real = Math.floor(r() * K), m = (A.est + B.est) / 2;
    st.lineup = { real, picked: null, panels: Array.from({ length: K }, (_, i) => (i === real ? [B.est, A.est] : [m + B.se * normal(r), m + A.se * normal(r)])) };
  }
  const L = st.lineup, what = B.ref ? 'change' : 'difference';
  const z = (A.est - B.est) / Math.sqrt(A.se ** 2 + B.se ** 2), measurable = Math.abs(z) > 1.96;
  const left = B.ref ? String(p.ref) : B.label, right = B.ref ? String(p.latest) : A.label;
  let msg;
  if (L.picked === null) msg = `One of these six is the real ${what} (${esc(left)} → ${esc(right)}). The other five come from a world with no ${what}, drawn with NAEP's own sampling error. Which one is real?`;
  else if (L.picked === L.real) msg = measurable ? `You found it. The real ${what} stands out from chance, which is what a measurable ${what} looks like.`
    : `You found it, but chance ${what}s look much like it. NAEP does not call this a measurable ${what}; try a new lineup and see if you find it again.`;
  else msg = measurable ? `That one was chance. The real ${what} (outlined) is larger than most chance ones; look again.`
    : `That one was chance. The real ${what} (outlined) is hard to tell apart from chance, which is why NAEP does not call it a measurable ${what}.`;
  body.append(h(`<p class="gap-head">${msg}</p>`));
  if (L.picked !== null && !L.announced) { L.announced = true; announce(msg.replace(/<[^>]+>/g, '')); }
  // self-explanation after the pick (Chi et al. 1994): one tap on what made it hard, then the idea it points to
  if (L.picked !== null && t.depth !== 'expert') {
    if (!L.why) {
      const ask = h(`<div class="predict"><p class="bar-note">What made it ${L.picked === L.real ? 'easy or hard' : 'hard'} to spot?</p><div class="controls" role="group" aria-label="What made it hard">
        <button type="button" class="chip" data-w="alike">The chance ones looked just as big</button><button type="button" class="chip" data-w="small">The real ${what} was small</button>
        <button type="button" class="chip" data-w="stood">The real one stood out</button><button type="button" class="chip chip--ghost" data-w="guess">I guessed</button></div></div>`);
      ask.querySelectorAll('[data-w]').forEach((x) => x.addEventListener('click', () => { L.why = x.dataset.w; ctx.log?.('lineup_why', { why: L.why, correct: L.picked === L.real }); ctx.rerender(); }));
      body.append(ask);
    } else {
      const fb = { alike: `That is the key idea: when chance ${what}s are as big as the real one, a single sample can't tell them apart.`,
        small: `Size alone isn't the test: a small ${what} can be measurable if the samples are large, and a big one may not be if they are small.`,
        stood: measurable ? `Right: a ${what} that stands out from chance is what NAEP calls measurable.` : `It may have stood out this time, but in new lineups it often won't; NAEP doesn't call it measurable.`,
        guess: `Guessing finds the real one 1 time in 6. Try a new lineup and see if you can do better than that.` }[L.why];
      body.append(h(`<p class="bar-note">${fb}</p>`));
    }
  }
  const all = L.panels.flat(), lo = Math.min(...all) - 1, hi = Math.max(...all) + 1;
  const grid = document.createElement('div');
  grid.className = 'lineup';
  L.panels.forEach(([b, a], i) => {
    const btn = document.createElement('button');
    btn.type = 'button';
    btn.className = 'lineup-cell' + (L.picked !== null && i === L.real ? ' real' : '') + (L.picked === i ? ' picked' : '');
    btn.setAttribute('aria-label', `Option ${i + 1}: ${b.toFixed(1)} to ${a.toFixed(1)}`);
    const W = 120, H = 80, y = (v) => 8 + (1 - (v - lo) / (hi - lo)) * (H - 16);
    const svg = el('svg', { viewBox: `0 0 ${W} ${H}`, 'aria-hidden': 'true' }, btn);
    el('line', { x1: 30, x2: 90, y1: y(b), y2: y(a), stroke: 'var(--ink-2)', 'stroke-width': 2 }, svg);
    el('circle', { cx: 30, cy: y(b), r: 4.5, fill: B.ref ? 'var(--seq-300)' : ctx.color(B.key) }, svg);
    el('circle', { cx: 90, cy: y(a), r: 4.5, fill: ctx.color(A.key) }, svg);
    if (L.picked === null) btn.addEventListener('click', () => { L.picked = i; ctx.log?.('lineup_pick', { correct: i === L.real }); ctx.noteDid?.(i === L.real ? 'lineup_right' : 'lineup_wrong', t.type); ctx.rerender(); });
    else btn.disabled = true;
    grid.append(btn);
  });
  body.append(grid);
  const ctr = h(`<div class="controls"><button type="button" class="chip chip--ghost" data-new>New lineup</button>
    <span class="muted">Left dot: ${esc(left)} · right dot: ${esc(right)} · same scale in every panel</span></div>`);
  ctr.querySelector('[data-new]').addEventListener('click', () => { st.lineup = null; st.seed += 1; ctx.rerender(); });
  body.append(ctr);
  if (t.depth === 'expert') body.append(h(`<div class="bar-note">${what[0].toUpperCase() + what.slice(1)} ${(A.est - B.est).toFixed(1)}, SE ${Math.sqrt(A.se ** 2 + B.se ** 2).toFixed(2)}, z = ${z.toFixed(2)}. With six panels, picking the real one by luck happens 1 time in 6.</div>`));
}

function recoveryView(body, t, ctx) {
  const p = t.props;
  const trend = p.trend.filter((x) => x.est != null);
  const last = trend.at(-1);
  if (!last || trend.length < 2) { body.append(h('<p class="bar-note">Recovery needs a trend over time.</p>')); return; }
  const targets = [];
  if (p.target != null && p.target > last.est) targets.push({ id: 'pre', label: `its ${p.target_year} level`, v: p.target });
  for (const it of usable(p.items)) if (it.key !== p.focus && it.est > last.est) targets.push({ id: it.key, label: it.label, v: it.est });
  const best = usable(p.pool).sort((a, b) => b.est - a.est)[0];
  if (best && best.est > last.est) targets.push({ id: 'best', label: `the top ${p.pool_kind === 'districts' ? 'district' : 'state'} today (${best.label})`, v: best.est });
  targets.push({ id: 'plus5', label: '5 points above today', v: last.est + 5 });
  const st = (t._rec ||= { gain: 1.5, target: targets[0].id });
  if (!targets.find((x) => x.id === st.target)) st.target = targets[0].id;
  const T = targets.find((x) => x.id === st.target);
  const focusLabel = (p.items.find((i) => i.key === p.focus) || {}).label || 'This group';
  const ctr = h(`<div class="controls rec-controls">
    <label>Gain per assessment <input type="range" min="-2" max="6" step="0.5" value="${st.gain}"> <b>${st.gain >= 0 ? '+' : ''}${st.gain}</b> points</label>
    <label>Target <select>${targets.map((x) => `<option value="${x.id}" ${x.id === st.target ? 'selected' : ''}>${esc(x.label)}: ${x.v.toFixed(0)}</option>`).join('')}</select></label></div>`);
  ctr.querySelector('input').addEventListener('input', (e) => { st.gain = +e.target.value; ctx.rerender(); });
  ctr.querySelector('select').addEventListener('change', (e) => { st.target = e.target.value; ctx.rerender(); });
  body.append(ctr);
  const cycle = p.cycle_years || 2;
  const gap = T.v - last.est;
  const cycles = st.gain > 0 ? Math.ceil(gap / st.gain) : Infinity;
  // a range, not one year: the same band the chart draws (today's error plus a point of drift per assessment)
  const range = () => {
    const sd = (k) => Math.sqrt(last.se ** 2 + k * k), hit = (k, z) => last.est + k * st.gain + z * 1.96 * sd(k) >= T.v;
    let early = 0; while (early < 40 && !hit(early, 1)) early++;
    let late = cycles; while (late < 40 && !hit(late, -1)) late++;
    const ye = last.year + Math.max(1, early) * cycle, yl = last.year + late * cycle;
    return ye >= yl ? '' : late > cycles + 15 ? `, but plausibly as early as ${ye} or much later` : `, but plausibly anywhere from ${ye} to ${yl}`;
  };
  const yearHit = last.year + cycles * cycle;
  const msg = st.gain <= 0 ? `At ${st.gain} points per assessment, ${esc(focusLabel)} would never reach ${esc(T.label)}.`
    : `At +${st.gain} points per assessment (every ${cycle} years), ${esc(focusLabel)} would reach ${esc(T.label)} around <b>${yearHit}</b>, ${cycles} assessment${cycles === 1 ? '' : 's'} from now${range()}.`;
  const recent = trend.length >= 3 ? (trend.at(-1).est - trend.at(-3).est) / 2 : trend.at(-1).est - trend.at(-2).est;
  body.append(h(`<p class="gap-head">${msg}</p>`));
  const host = document.createElement('div');
  host.className = 'chart';
  host.style.minHeight = '200px';
  body.append(host);
  requestAnimationFrame(() => {
    const W = Math.max(260, host.clientWidth), H = 210, M = { t: 12, r: 16, b: 26, l: 38 };
    const horizon = Math.min(Number.isFinite(cycles) ? cycles + 1 : 8, 15);
    const proj = Array.from({ length: horizon + 1 }, (_, k) => ({ year: last.year + k * cycle, est: last.est + k * st.gain, sd: Math.sqrt(last.se ** 2 + (k * 1.0) ** 2) }));
    const xs = [...trend.map((d) => d.year), ...proj.map((d) => d.year)];
    const vs = [...trend.map((d) => d.est), ...proj.map((d) => d.est + 1.96 * d.sd), ...proj.map((d) => d.est - 1.96 * d.sd), T.v];
    const x0 = Math.min(...xs), x1 = Math.max(...xs); let lo = Math.min(...vs) - 2, hi = Math.max(...vs) + 2;
    const x = (v) => M.l + (v - x0) / (x1 - x0) * (W - M.l - M.r), y = (v) => M.t + (1 - (v - lo) / (hi - lo)) * (H - M.t - M.b);
    const svg = el('svg', { viewBox: `0 0 ${W} ${H}`, role: 'img', 'aria-label': 'Recovery scenario' }, host);
    const step = (hi - lo) > 40 ? 10 : 5;
    for (let v = Math.ceil(lo / step) * step; v <= hi; v += step) { el('line', { x1: M.l, x2: W - M.r, y1: y(v), y2: y(v), stroke: 'var(--grid)' }, svg); const tx = el('text', { x: M.l - 6, y: y(v) + 4, 'text-anchor': 'end' }, svg); tx.textContent = v; }
    for (let yr = Math.ceil(x0 / 5) * 5; yr <= x1; yr += 5) { const tx = el('text', { x: x(yr), y: H - 8, 'text-anchor': 'middle' }, svg); tx.textContent = yr; }
    el('path', { d: proj.map((d, k) => `${k ? 'L' : 'M'}${x(d.year)},${y(d.est + 1.96 * d.sd)}`).join('') + [...proj].reverse().map((d) => `L${x(d.year)},${y(d.est - 1.96 * d.sd)}`).join('') + 'Z', fill: 'var(--series-1)', opacity: 0.12 }, svg);
    el('line', { x1: M.l, x2: W - M.r, y1: y(T.v), y2: y(T.v), stroke: 'var(--ink-2)', 'stroke-dasharray': '3 3' }, svg);
    const tl = el('text', { x: W - M.r, y: y(T.v) - 5, 'text-anchor': 'end', class: 'lbl-ink' }, svg); tl.textContent = `target ${T.v.toFixed(0)}`;
    el('path', { d: trend.map((d, k) => `${k ? 'L' : 'M'}${x(d.year)},${y(d.est)}`).join(''), fill: 'none', stroke: 'var(--series-1)', 'stroke-width': 2 }, svg);
    el('path', { d: proj.map((d, k) => `${k ? 'L' : 'M'}${x(d.year)},${y(d.est)}`).join(''), fill: 'none', stroke: 'var(--series-1)', 'stroke-width': 2, 'stroke-dasharray': '5 4' }, svg);
    for (const d of trend) el('circle', { cx: x(d.year), cy: y(d.est), r: 3, fill: 'var(--series-1)' }, svg);
  });
  body.append(h(`<div class="bar-note">Scenario, not a forecast. Recent pace: ${recent >= 0 ? '+' : ''}${recent.toFixed(1)} points per assessment. Band: today's standard error plus ±1 point of assumed uncertainty per assessment.</div>`));
}

function shrinkageView(body, t, ctx) {
  const p = t.props;
  const pool = usable(p.pool);
  if (pool.length < 5) { body.append(h('<p class="bar-note">Shrinkage needs results for all states or districts.</p>')); return; }
  const mu = pool.reduce((s, x) => s + x.est, 0) / pool.length;
  const v = pool.reduce((s, x) => s + (x.est - mu) ** 2, 0) / (pool.length - 1);
  const ms = pool.reduce((s, x) => s + x.se ** 2, 0) / pool.length;
  const tauHat = Math.sqrt(Math.max(0.25, v - ms));
  const st = (t._shr ||= { tau: +tauHat.toFixed(1) });
  const shr = pool.map((x) => { const w = (1 / x.se ** 2) / (1 / x.se ** 2 + 1 / st.tau ** 2); return { ...x, post: w * x.est + (1 - w) * mu, w }; });
  const rawRank = Object.fromEntries([...shr].sort((a, b) => b.est - a.est).map((x, i) => [x.key, i + 1]));
  const postRank = Object.fromEntries([...shr].sort((a, b) => b.post - a.post).map((x, i) => [x.key, i + 1]));
  const moved = shr.filter((x) => rawRank[x.key] !== postRank[x.key]).length;
  const kind = p.pool_kind === 'districts' ? 'district' : 'state', exp = t.depth === 'expert';
  const ctr = h(`<div class="controls"><label>${exp ? `Between-${kind} spread τ` : `How much ${kind}s truly differ`} <input type="range" min="0.5" max="${Math.max(15, Math.ceil(tauHat * 2))}" step="0.5" value="${st.tau}"> <b>${st.tau.toFixed(1)}</b></label>
    <button type="button" class="chip chip--ghost" data-est>${exp ? `Use estimate (${tauHat.toFixed(1)})` : 'Reset to the data\'s estimate'}</button></div>`);
  ctr.querySelector('input').addEventListener('input', (e) => { st.tau = +e.target.value; ctx.rerender(); });
  ctr.querySelector('[data-est]').addEventListener('click', () => { st.tau = +tauHat.toFixed(1); ctx.rerender(); });
  body.append(ctr);
  const top = [...shr].sort((a, b) => b.post - a.post)[0];
  body.append(h(`<p class="gap-head">Pulled toward the average (${mu.toFixed(0)}), <b style="font-size:15px">${moved}</b> of ${pool.length} ${p.pool_kind} change rank; top: ${esc(top.label)}.</p>`));
  const sorted = [...shr].sort((a, b) => b.post - a.post);
  const lo = Math.min(...shr.map((x) => Math.min(x.est, x.post))) - 1, hi = Math.max(...shr.map((x) => Math.max(x.est, x.post))) + 1;
  const pos = (val) => ((val - lo) / (hi - lo)) * 100;
  const hl = new Set([p.focus, ...p.items.map((i) => i.key)]);
  body.append(h(`<div class="ranks shr" style="max-height:330px">${sorted.map((x) => {
    const a = pos(x.est), b = pos(x.post);
    return `<div class="rk-row ${hl.has(x.key) ? 'hl' : ''}" data-k="${x.key}"><span class="name">${esc(x.label)}</span><div class="rk-track">
      <i class="shr-line" style="left:${Math.min(a, b)}%;width:${Math.abs(a - b)}%"></i><i class="shr-raw" style="left:${a}%"></i><i class="shr-post" style="left:${b}%"></i></div>
      <span class="rk-val">#${rawRank[x.key]}→#${postRank[x.key]}</span></div>`;
  }).join('')}</div>`));
  body.querySelectorAll('.shr .rk-row').forEach((row) => {
    const x = shr.find((s) => s.key === row.dataset.k);
    row.addEventListener('pointermove', (e) => showTip(`<b>${esc(x.label)}</b><div class="tt-row"><span>Reported</span><span>${x.est.toFixed(1)} (SE ${x.se.toFixed(1)})</span></div>
      <div class="tt-row"><span>Shrunk</span><span>${x.post.toFixed(1)}</span></div><div class="tt-row"><span>Weight on own data</span><span>${Math.round(x.w * 100)}%</span></div>`, e.clientX, e.clientY));
    row.addEventListener('pointerleave', hideTip);
  });
  if (!exp) body.append(h(`<div class="bar-note">○ the reported result → ● the result pulled toward the average. A result from a small or noisy sample is pulled further, because part of what made it high or low was luck. Move the slider to assume ${kind}s truly differ more or less.</div>`));
  else body.append(h(`<div class="bar-note">○ reported estimate → ● empirical-Bayes estimate. Places with larger standard errors move more. τ is estimated from the spread of results minus sampling noise; drag it to see how the assumption changes the ranking.</div>`));
}

// ------------------------------------------------------------------ districts tile
export function districts(body, t, ctx) {
  const p = t.props;
  const items = p.items.filter((i) => i.value !== null);
  if (!items.length) { body.append(h('<p class="bar-note">District results are not available for this selection.</p>')); return; }
  const mode = t.preset;
  const val = (i) => (mode === 'vs_large_city' ? i.value - p.large_city : mode === 'change' ? (i.ref_value == null ? null : i.value - i.ref_value) : i.value);
  const rows = items.map((i) => ({ ...i, v: val(i) })).filter((i) => i.v !== null).sort((a, b) => b.v - a.v);
  const hl = new Set(p.highlight || []);
  const expert = t.depth === 'expert';
  let html = '';
  if (mode === 'rank') {
    const lo = Math.min(...rows.map((r) => r.value - 1.96 * (r.se || 0)), p.large_city ?? Infinity) - 1;
    const hi = Math.max(...rows.map((r) => r.value + 1.96 * (r.se || 0)), p.large_city ?? -Infinity) + 1;
    const pos = (v) => ((v - lo) / (hi - lo)) * 100;
    html = rows.map((r) => `<div class="rk-row ${hl.has(r.key) ? 'hl' : ''}" data-k="${r.key}"><span class="name">${esc(r.label)}</span><div class="rk-track">
      ${r.se ? `<i class="rk-range" style="left:${pos(r.value - 1.96 * r.se)}%;width:${pos(r.value + 1.96 * r.se) - pos(r.value - 1.96 * r.se)}%"></i>` : ''}
      <i class="rk-dot" style="left:${pos(r.value)}%"></i>${p.large_city != null ? `<i class="rk-ref" style="left:${pos(p.large_city)}%"></i>` : ''}</div>
      <span class="rk-val">${fmt(r.value, t.unit, true)}${expert && r.se ? `<span class="rk-se"> ±${(1.96 * r.se).toFixed(1)}</span>` : ''}</span></div>`).join('');
  } else {
    const m = Math.max(1, ...rows.map((r) => Math.abs(r.v)));
    html = rows.map((r) => `<div class="diff-row rk-row ${hl.has(r.key) ? 'hl' : ''}" data-k="${r.key}"><span class="name">${esc(r.label)}</span>
      <div class="diff-track"><span class="zero"></span><i style="${r.v >= 0 ? 'left:50%' : `left:${50 - (Math.abs(r.v) / m) * 50}%`};width:${(Math.abs(r.v) / m) * 50}%;background:var(--seq-400)"></i></div>
      <span class="rk-val">${r.v >= 0 ? '+' : ''}${r.v.toFixed(1)}</span></div>`).join('');
  }
  // one colour either way: these differences aren't tested for significance, so red and blue would claim too much
  const ref = mode === 'rank' && p.large_city != null ? `<div class="legend"><span class="mk"><i class="sw-line"></i>Large-city average, ${fmt(p.large_city, t.unit, true)}</span><span class="mk"><i class="sw-range"></i>margin of error</span></div>` : '';
  body.append(h(`${ref}<div class="ranks${expert && mode === 'rank' ? ' ranks--se' : ''}" style="max-height:330px">${html}</div>`));
  const lcTied = mode === 'rank' && p.large_city != null ? rows.filter((r) => r.se && Math.abs(r.value - p.large_city) < 1.96 * r.se).length : 0;
  const note = mode === 'rank' ? `${p.year}. Each bar is a district's margin of error (95%).${expert ? ` Margins are ±1.96 standard errors. ${lcTied} of ${rows.length} districts have the large-city average inside their margin (a rough check; NAEP's own tests are in the comparison tool).` : ''}`
    : mode === 'vs_large_city' ? `${p.year}. Difference from large city (${fmt(p.large_city, t.unit, true)}); not tested for significance here.`
      : `Change from ${p.ref_year} to ${p.year}; districts that joined later are left out.`;
  const sortedBy = mode === 'rank' ? 'average score' : mode === 'vs_large_city' ? 'difference from large city' : 'change';
  body.append(h(`<div class="bar-note">Sorted by ${sortedBy}, highest first. ${note} Click a district to add it.</div>`));
  body.querySelectorAll('.rk-row').forEach((row) => {
    const r = rows.find((x) => x.key === row.dataset.k);
    row.addEventListener('pointermove', (e) => showTip(`<b>${esc(r.label)}</b><div class="tt-row"><span>${p.year}</span><span>${fmt(r.value, t.unit, true)}${r.se ? ` ± ${(1.96 * r.se).toFixed(1)}` : ''}</span></div>` +
      (r.ref_value != null ? `<div class="tt-row"><span>${p.ref_year}</span><span>${fmt(r.ref_value, t.unit, true)}</span></div>` : ''), e.clientX, e.clientY));
    row.addEventListener('pointerleave', hideTip);
    row.addEventListener('click', () => { hideTip(); ctx.addPlace(r.key); });
    clickable(row, `${r.label}, ${fmt(r.value, t.unit, true)}. Add to the comparison`);
  });
}

// rows that add a place work from the keyboard too (WCAG 2.1.1)
function clickable(row, label) {
  row.setAttribute('role', 'button'); row.tabIndex = 0; row.setAttribute('aria-label', label);
  row.addEventListener('keydown', (e) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); row.click(); } });
}
