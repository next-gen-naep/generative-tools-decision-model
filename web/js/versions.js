// Versions of existing tools that the app picks by rule from the question's words (server/compose.py _rule_preset).
// Each teaches the same dynamic as its tool, from a new angle:
//   keystat "context"     how big a change is, against yardsticks on the same scale (noise)
//   trend "steps"         each change from one assessment to the next, and which ones NAEP calls real (noise)
//   levels "cuts"         where the Basic and Proficient cut scores sit in the spread of students (levels)
//   who "within"          two places compared within each student group (who)
//   simulate "samplesize" how a sample's margin of error shrinks as the sample grows (noise)
import { el, fmt, showTip, hideTip } from './charts.js';

const h = (html) => { const t = document.createElement('template'); t.innerHTML = html.trim(); return t.content; };
const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const pts = (v) => `${Math.abs(v) >= 9.5 ? Math.round(Math.abs(v)) : Math.abs(v).toFixed(1)} point${Math.abs(v) === 1 ? '' : 's'}`;
const signed = (v, dp = 0) => `${v > 0 ? '+' : v < 0 ? '−' : ''}${Math.abs(v).toFixed(dp)}`;
const pct = (x) => `${Math.round(x * 100)}%`;
function rng(seed) { let a = seed >>> 0; return () => { a = (a + 0x6D2B79F5) >>> 0; let t = a; t = Math.imul(t ^ (t >>> 15), t | 1); t ^= t + Math.imul(t ^ (t >>> 7), t | 61); return ((t ^ (t >>> 14)) >>> 0) / 4294967296; }; }
function normal(r) { let u = 0, v = 0; while (!u) u = r(); while (!v) v = r(); return Math.sqrt(-2 * Math.log(u)) * Math.cos(2 * Math.PI * v); }
const tipOn = (node, html) => {
  node.addEventListener('pointermove', (e) => showTip(html, e.clientX, e.clientY));
  node.addEventListener('pointerleave', hideTip);
};

// ---------------------------------------------------------------------------------------------------------------
// How big is it? A change set beside its margin of error, the spread of students and the distance between two
// achievement levels, all in scale points (Bloom, Hill, Black & Lipsey 2008: an effect size means little without
// benchmarks). Deliberately no months or grade levels: NAEP's scale is not built for that conversion.
export function contextView(body, t) {
  const p = t.props, c = p.context;
  const intro = t.depth === 'intro', expert = t.depth === 'expert';
  const ad = Math.abs(c.diff), word = c.diff < 0 ? 'drop' : 'rise';
  const real = c.sig && c.sig !== 'ns';
  const verdict = real ? `a measurable ${word} by NAEP's test` : c.sig === 'ns' ? "not a measurable change by NAEP's test" : 'not tested by NAEP';
  body.append(h(`<p class="gap-head"><b style="font-size:17px">${signed(c.diff, 1)} points</b> in ${esc(p.place)} from ${c.from_year} to ${p.year}, ${verdict}.
    ${p.value != null ? `<span class="muted">Now ${fmt(p.value, t.unit)}.</span>` : ''}</p>`));
  const lv = c.cuts ? c.cuts[1] - c.cuts[0] : null;
  const bars = [
    { label: `This ${word}`, v: ad, main: true },
    { label: 'Its margin of error', v: c.margin, note: 'how far the change could be off by sampling alone' },
    { label: intro ? 'How far apart students typically score' : 'Spread of students (one standard deviation)', v: c.sd, note: 'a typical distance between one student and the average' },
  ];
  if (lv) bars.push({ label: 'From Basic to Proficient', v: lv, note: `the distance between the two cut scores, ${c.cuts[0]} and ${c.cuts[1]}` });
  const max = Math.max(...bars.map((b) => b.v));
  const wrap = document.createElement('div');
  wrap.className = 'bars yardsticks';
  for (const b of bars) {
    const color = b.main ? (real ? (c.diff < 0 ? 'var(--div-neg)' : 'var(--div-pos)') : 'var(--muted-mark)') : 'var(--seq-250)';
    const row = h(`<div class="bar-row${b.main ? ' focus' : ''}"><span class="name">${esc(b.label)}</span>
      <div class="bar-track" role="img" aria-label="${esc(`${b.label}: ${b.v.toFixed(1)} points`)}"><div class="bar-fill" style="width:${(b.v / max * 100).toFixed(1)}%;background:${color}"></div></div>
      <span class="bar-val">${b.v.toFixed(1)}</span></div>`).firstChild;
    tipOn(row, `<b>${esc(b.label)}</b><div class="tt-row"><span>Scale points</span><span>${b.v.toFixed(1)}</span></div>${b.note ? `<div>${esc(b.note)}</div>` : ''}`);
    wrap.append(row);
  }
  body.append(wrap);
  const es = ad / c.sd;
  const lines = [`The ${word} is about ${pct(es)} of the spread between students${lv ? ` and ${pct(ad / lv)} of the distance from Basic to Proficient` : ''}.`];
  lines.push(real ? `It is ${(ad / c.margin).toFixed(1)} times its margin of error, so sampling alone is unlikely to explain it.`
    : `NAEP doesn't call it a measurable change, so much of it could be sampling error.`);
  if (!intro) lines.push('An average that moves a few points can still mean many students crossing a cut score, so the achievement levels are worth a look too.');
  if (expert) lines.push(`Standardized change (change ÷ student standard deviation): d = ${(c.diff / c.sd).toFixed(2)}.`);
  body.append(h(`<p class="bar-note outcome-note">${lines.join(' ')}</p>
    <div class="bar-note">All bars are in NAEP scale points (0–500). We don't convert points into months or grade levels: NAEP's scale isn't built for that.</div>`));
}

// ---------------------------------------------------------------------------------------------------------------
// Step by step: one bar per change from one assessment to the next. Solid if NAEP's test calls the step real,
// outlined if it isn't measurable. Where NAEP's test of a step isn't in the data, an approximate test from the two
// standard errors is used and marked (it leaves out linking error, so it can call a step real that NAEP wouldn't).
export function stepsView(body, t, ctx) {
  const p = t.props;
  const st = (t._steps ||= { key: p.focus });
  const sigOf = new Map((p.steps || []).map((s) => [`${s.juris}|${s.from}|${s.to}`, s.sig]));
  const series = p.series.filter((s) => s.points.filter((pt) => pt.value != null).length >= 3);
  const s = series.find((x) => x.key === st.key) || series.find((x) => x.key === p.focus) || series[0];
  if (!s) { body.append(h('<p class="bar-note">A step-by-step view needs at least three assessment years.</p>')); return; }
  if (series.length > 1) {
    const ctr = h(`<div class="controls"><label>Show <select>${series.map((x) => `<option value="${esc(x.key)}" ${x === s ? 'selected' : ''}>${esc(x.label)}</option>`).join('')}</select></label></div>`);
    ctr.querySelector('select').addEventListener('change', (e) => { st.key = e.target.value; ctx.rerender(); });
    body.append(ctr);
  }
  const P = s.points.filter((pt) => pt.value != null);
  const steps = P.slice(1).map((b, i) => {
    const a = P[i], d = b.value - a.value;
    let sig = sigOf.get(`${s.key}|${a.year}|${b.year}`), approx = false;
    if (!sig && a.se && b.se) { approx = true; sig = Math.abs(d / Math.hypot(a.se, b.se)) > 1.96 ? (d > 0 ? 'higher' : 'lower') : 'ns'; }
    return { a, b, d, real: !!sig && sig !== 'ns', tested: !!sig, approx };
  });
  const up = steps.filter((x) => x.real && x.d > 0).length, down = steps.filter((x) => x.real && x.d < 0).length;
  const chance = steps.filter((x) => x.tested && !x.real).length;
  const parts = [up && `${up} up`, down && `${down} down`].filter(Boolean).join(', ');
  const unitW = t.unit === '%' ? 'percentage points' : 'points';
  // whole-number steps can add up to a different total than the other trend views show (−6 against −8): say the
  // total, and keep a decimal on the bars when the rounded steps don't add up to it
  const total = P.at(-1).value - P[0].value;
  const dp = steps.reduce((a, x) => a + Math.round(x.d), 0) !== Math.round(total) ? 1 : 0;
  body.append(h(`<p class="gap-head">Of ${steps.length} steps for <b>${esc(s.label)}</b>, ${up + down === 0 ? 'none was' : `<b>${up + down}</b> ${up + down === 1 ? 'was' : 'were'}`} a measurable change by NAEP's test${parts ? ` (${parts})` : ''}${chance ? `; the other ${chance} ${chance === 1 ? 'was' : 'were'} not` : ''}. Together they add up to <b>${signed(total, dp)}</b> ${unitW} from ${P[0].year} to ${P.at(-1).year}.</p>`));
  const host = document.createElement('div');
  host.className = 'chart';
  host.style.minHeight = '210px';
  body.append(host);
  requestAnimationFrame(() => {
    const W = Math.max(260, host.clientWidth), H = 210, M = { t: 22, r: 8, b: 26, l: 34 };
    const m = Math.max(t.unit === '%' ? 3 : 3, ...steps.map((x) => Math.abs(x.d))) * 1.18;
    const y = (v) => M.t + (1 - (v + m) / (2 * m)) * (H - M.t - M.b);
    const bw = (W - M.l - M.r) / steps.length, x = (i) => M.l + i * bw;
    const svg = el('svg', { viewBox: `0 0 ${W} ${H}`, role: 'img',
      'aria-label': `Change from each assessment to the next for ${s.label}: ${steps.map((x) => `${x.a.year} to ${x.b.year} ${signed(x.d, 1)}${x.real ? ', measurable' : x.tested ? ', not measurable' : ''}`).join('; ')}` }, host);
    const tick = m > 12 ? 5 : m > 5 ? 2 : 1;
    for (let v = -Math.floor(m / tick) * tick; v <= m; v += tick) {
      el('line', { x1: M.l, x2: W - M.r, y1: y(v), y2: y(v), stroke: v === 0 ? 'var(--ink-2)' : 'var(--grid)', 'stroke-width': v === 0 ? 1.2 : 1 }, svg);
      const tx = el('text', { x: M.l - 6, y: y(v) + 4, 'text-anchor': 'end' }, svg); tx.textContent = v > 0 ? `+${v}` : v;
    }
    const narrow = bw < 34;
    steps.forEach((sp, i) => {
      const color = sp.d >= 0 ? 'var(--div-pos)' : 'var(--div-neg)';
      const x0 = x(i) + bw * 0.18, w = bw * 0.64, top = y(Math.max(0, sp.d)), hgt = Math.max(1.5, Math.abs(y(sp.d) - y(0)));
      el('rect', { x: x0, y: top, width: w, height: hgt, rx: 2, fill: sp.real ? color : 'var(--surface, transparent)', stroke: sp.real ? 'none' : 'var(--ink-2)', 'stroke-width': 1.5, 'stroke-dasharray': sp.real ? null : '3 2' }, svg);
      const lv = el('text', { x: x0 + w / 2, y: sp.d >= 0 ? top - 5 : top + hgt + 13, 'text-anchor': 'middle', class: 'lbl-ink' }, svg);
      lv.textContent = `${signed(sp.d, dp)}${sp.approx ? '†' : ''}`;
      if (!narrow || i % 2 === steps.length % 2 || i === steps.length - 1) { const yl = el('text', { x: x0 + w / 2, y: H - 8, 'text-anchor': 'middle' }, svg); yl.textContent = narrow ? `’${String(sp.b.year).slice(2)}` : sp.b.year; }
      const hit = el('rect', { x: x(i), y: M.t, width: bw, height: H - M.t - M.b, fill: 'transparent' }, svg);
      tipOn(hit, `<b>${esc(s.label)}, ${sp.a.year} to ${sp.b.year}</b><div class="tt-row"><span>Change</span><span>${signed(sp.d, 1)}</span></div>
        <div>${sp.real ? "A measurable change by NAEP's test" : sp.tested ? 'Not a measurable change' : 'Not tested'}${sp.approx ? ' (approximate test)' : ''}</div>`);
    });
  });
  const anyApprox = steps.some((x) => x.approx);
  body.append(h(`<div class="legend"><span class="mk"><i class="sw" style="background:var(--div-pos)"></i>Measurable rise</span><span class="mk"><i class="sw" style="background:var(--div-neg)"></i>Measurable drop</span>
      <span class="mk"><i class="sw sw--outline"></i>Not measurable</span></div>
    <div class="bar-note">Each bar is the change in ${unitW} from the previous assessment to the year below it.${dp ? ' Rounded to whole points the bars would not add up to the total, so they keep one decimal.' : ''}${anyApprox ? " † NAEP's own test of this step isn't in the data; this one uses an approximate test from the two margins of error." : ''} ${t.depth === 'intro' ? 'Small steps up and down are often sampling noise; look for the solid bars.' : 'A run of steps that are each not measurable can still add up to a real change over a longer span; Trend over time tests each year against the latest.'}</div>`));
}

// ---------------------------------------------------------------------------------------------------------------
// Where the bars sit: the spread of one place's students (10th to 90th percentile) with the Basic and Proficient
// cut scores drawn across it, so "Proficient" reads as a point on the scale, not a grade level.
export function cutsView(body, t) {
  const p = t.props, c = p.cuts, q = c.pct;
  const intro = t.depth === 'intro', expert = t.depth === 'expert';
  const row = (p.rows || []).find((r) => r.label === c.place) || (p.rows || [])[0];
  const atProf = row ? (row.at_or_above_proficient ?? (row.proficient ?? 0) + (row.advanced ?? 0)) : null;
  const atBasic = row ? 100 - (row.below ?? 0) : null;
  const rel = (cut) => (cut < q.p10 ? 'below the 10th percentile' : cut < q.p25 ? 'between the 10th and 25th percentiles' : cut < q.p50 ? 'below the middle student'
    : cut < q.p75 ? 'between the middle student and the 75th percentile' : cut < q.p90 ? 'between the 75th and 90th percentiles' : 'above the 90th percentile');
  const head = intro
    ? `Proficient starts at a score of <b>${c.proficient}</b>; Basic at <b>${c.basic}</b>. The middle student in ${esc(c.place)} scores <b>${Math.round(q.p50)}</b>${atProf != null ? `, and about ${Math.round(atProf)}% reach Proficient` : ''}.`
    : `Proficient starts at <b>${c.proficient}</b> and Basic at <b>${c.basic}</b> on NAEP's 0–500 scale. In ${esc(c.place)}, the Proficient cut sits ${rel(c.proficient)}${atProf != null ? `: ${Math.round(atProf)}% of students score at or above it` : ''}${atBasic != null ? `, and ${Math.round(atBasic)}% at or above Basic` : ''}.`;
  body.append(h(`<p class="gap-head">${head}</p>`));
  const host = document.createElement('div');
  host.className = 'chart';
  host.style.minHeight = '150px';
  body.append(host);
  requestAnimationFrame(() => {
    const W = Math.max(260, host.clientWidth), H = 150, M = { l: 12, r: 12 };
    const lo = Math.floor((Math.min(q.p10, c.basic) - 12) / 10) * 10, hi = Math.ceil((Math.max(q.p90, c.proficient) + 12) / 10) * 10;
    const x = (v) => M.l + (v - lo) / (hi - lo) * (W - M.l - M.r);
    const svg = el('svg', { viewBox: `0 0 ${W} ${H}`, role: 'img',
      'aria-label': `${c.place}, ${c.year}: 10th percentile ${Math.round(q.p10)}, middle ${Math.round(q.p50)}, 90th percentile ${Math.round(q.p90)}. Basic starts at ${c.basic}, Proficient at ${c.proficient}.` }, host);
    const by = 58, bh = 34;
    el('rect', { x: x(q.p10), y: by, width: x(q.p90) - x(q.p10), height: bh, rx: 4, fill: 'var(--seq-200)' }, svg);
    el('rect', { x: x(q.p25), y: by, width: x(q.p75) - x(q.p25), height: bh, fill: 'var(--seq-400)' }, svg);
    el('line', { x1: x(q.p50), x2: x(q.p50), y1: by - 4, y2: by + bh + 4, stroke: 'var(--ink)', 'stroke-width': 2.5 }, svg);
    for (const [k, lab] of [['p10', '10th'], ['p25', '25th'], ['p50', 'middle'], ['p75', '75th'], ['p90', '90th']]) {
      const tx = el('text', { x: x(q[k]), y: by + bh + 18, 'text-anchor': 'middle' }, svg); tx.textContent = lab;
      tipOn(tx, `<b>${lab === 'middle' ? 'Middle student (50th percentile)' : `${lab} percentile`}</b><div class="tt-row"><span>Score</span><span>${Math.round(q[k])}</span></div>`);
    }
    for (const [v, lab] of [[c.basic, 'Basic'], [c.proficient, 'Proficient']]) {
      el('line', { x1: x(v), x2: x(v), y1: 26, y2: by + bh + 6, stroke: 'var(--ink-2)', 'stroke-width': 1.5, 'stroke-dasharray': '4 3' }, svg);
      const tx = el('text', { x: x(v), y: 18, 'text-anchor': 'middle', class: 'lbl-ink' }, svg); tx.textContent = `${lab} ${v}`;
    }
    if (c.mean != null) { el('path', { d: `M${x(c.mean)},${by - 2} l-5,-8 h10 z`, fill: 'var(--series-1)' }, svg); }
    for (let v = lo; v <= hi; v += (hi - lo) > 120 ? 20 : 10) { const tx = el('text', { x: x(v), y: H - 8, 'text-anchor': 'middle', class: 'axis-num' }, svg); tx.textContent = v; }
  });
  body.append(h(`<div class="legend"><span class="mk"><i class="sw" style="background:var(--seq-200)"></i>Middle 80% of students</span><span class="mk"><i class="sw" style="background:var(--seq-400)"></i>Middle half</span>
      <span class="mk"><svg width="12" height="12" aria-hidden="true"><line x1="6" y1="0" x2="6" y2="12" stroke="var(--ink)" stroke-width="2.5"/></svg>Middle student</span>${c.mean != null ? '<span class="mk"><svg width="12" height="10" aria-hidden="true"><path d="M1,1 h10 l-5,8 z" fill="var(--series-1)"/></svg>Average</span>' : ''}</div>
    <div class="bar-note">${esc(c.place)}, ${c.year}. Proficient is a high bar set by NAEP's governing board for solid command of challenging material; it is not the same as working at grade level.${expert ? ` Percentiles 10/25/50/75/90: ${['p10', 'p25', 'p50', 'p75', 'p90'].map((k) => Math.round(q[k])).join(' / ')}${c.mean != null ? `; average ${c.mean.toFixed(1)}` : ''}.` : ''}</div>`));
}

// ---------------------------------------------------------------------------------------------------------------
// Within groups: two places compared inside each student group, with NAEP's test for each, beside each place's mix
// of students. When the overall gap shrinks or reverses inside groups, the difference is partly who was tested
// (Simpson's paradox; Wainer 1986 on comparing states' NAEP results).
export function withinView(body, t, ctx) {
  const w = t.props.within, A = w.a, B = w.b;
  const intro = t.depth === 'intro';
  const rows = w.rows.filter((r) => (r.share_a ?? 100) >= 2 || (r.share_b ?? 100) >= 2).sort((r, s) => (s.share_a ?? 0) - (r.share_a ?? 0));
  const ca = ctx.color(A.key), cb = ctx.color(B.key);
  const who = (gap, sig) => (sig === 'ns' || !sig ? null : gap > 0 ? A : B);
  const overallGap = A.value != null && B.value != null ? A.value - B.value : null;
  const oWin = who(overallGap, w.overall_sig);
  const gA = rows.filter((r) => who(r.gap, r.sig) === A), gB = rows.filter((r) => who(r.gap, r.sig) === B), gN = rows.filter((r) => !who(r.gap, r.sig));
  const names = (rs) => rs.map((r) => `${r.label}`).join(', ');
  let head;
  if (oWin) {
    const other = oWin === A ? B : A, same = oWin === A ? gA : gB, rev = oWin === A ? gB : gA;
    head = `Overall, <b>${esc(oWin.label)}</b> scores ${pts(overallGap)} higher than ${esc(other.label)}. `;
    if (!same.length && rev.length && rev.length > gN.length) head += `But inside student groups the order <b>reverses</b>: ${esc(other.label)} scores higher for ${esc(names(rev))}${gN.length ? `, and ${esc(names(gN))} ${gN.length === 1 ? 'is' : 'are'} not measurably different` : ''}.`;
    else if (!same.length && rev.length) head += `But inside student groups, ${esc(oWin.label)} is <b>not measurably higher for any</b>: ${esc(other.label)} scores higher for ${esc(names(rev))}, and ${esc(names(gN))} ${gN.length === 1 ? 'is' : 'are'} not measurably different. Much of the overall gap comes from who was tested.`;
    else if (!same.length) head += `But inside student groups, <b>none</b> of the differences is measurable. Much of the overall gap comes from who was tested.`;
    else if (rev.length) head += `Inside groups it's mixed: ${esc(oWin.label)} is higher for ${esc(names(same))}, ${esc(other.label)} for ${esc(names(rev))}.`;
    else head += `${esc(oWin.label)} is also higher inside ${same.length === rows.length ? 'every' : `${same.length} of ${rows.length}`} student group${same.length === 1 ? '' : 's'}${gN.length ? `; ${esc(names(gN))} ${gN.length === 1 ? 'is' : 'are'} not measurably different` : ''}.`;
  } else {
    head = `Overall, ${esc(A.label)} and ${esc(B.label)} are not measurably different. Inside groups: ${gA.length ? `${esc(A.label)} is higher for ${esc(names(gA))}. ` : ''}${gB.length ? `${esc(B.label)} is higher for ${esc(names(gB))}. ` : ''}${!gA.length && !gB.length ? 'no measurable differences either.' : ''}`;
  }
  body.append(h(`<p class="gap-head">${head}</p>`));
  const all = [A.value, B.value, ...rows.flatMap((r) => [r.a, r.b])].filter((v) => v != null);
  let lo = Math.min(...all) - 4, hi = Math.max(...all) + 4;
  if (hi - lo < 24) { const mid = (lo + hi) / 2; lo = mid - 12; hi = mid + 12; }
  const pos = (v) => ((v - lo) / (hi - lo)) * 100;
  const verdict = (gap, sig) => { const x = who(gap, sig); return x ? `<span class="sig-tag hi">${esc(x.label)} higher</span>` : sig === 'ns' ? '<span class="sig-tag">not measurably different</span>' : '<span class="sig-tag">not tested</span>'; };
  const wrap = document.createElement('div');
  wrap.className = 'dots within';
  const line = (label, sub, a, b, gap, sig, cls = '') => {
    const lohi = [a, b].filter((v) => v != null);
    const seg = lohi.length === 2 ? `<b class="ci" style="left:${pos(Math.min(a, b)).toFixed(1)}%;width:${Math.abs(pos(a) - pos(b)).toFixed(1)}%;background:var(--axis)"></b>` : '';
    const r = h(`<div class="dot-row ${cls}"><span class="name">${esc(label)}${sub ? `<br><span class="tile-sub" style="display:inline">${sub}</span>` : ''}</span>
      <div class="dot-track" role="img" aria-label="${esc(`${label}: ${A.label} ${fmt(a, t.unit)}, ${B.label} ${fmt(b, t.unit)}`)}">${seg}
        ${a == null ? '' : `<i style="left:${pos(a).toFixed(1)}%;background:${ca}"></i>`}${b == null ? '' : `<i class="sq" style="left:${pos(b).toFixed(1)}%;background:${cb}"></i>`}</div>
      <span class="bar-val">${gap == null ? '‡' : signed(gap)} ${verdict(gap, sig)}</span></div>`).firstChild;
    tipOn(r, `<b>${esc(label)}</b><div class="tt-row"><span>${esc(A.label)}</span><span>${fmt(a, t.unit, true)}</span></div><div class="tt-row"><span>${esc(B.label)}</span><span>${fmt(b, t.unit, true)}</span></div>`);
    wrap.append(r);
  };
  line('All students', '', A.value, B.value, overallGap, w.overall_sig, 'focus');
  for (const r of rows) {
    const sh = r.share_a != null || r.share_b != null ? `${r.share_a != null ? Math.round(r.share_a) : '‡'}% · ${r.share_b != null ? Math.round(r.share_b) : '‡'}% of students` : '';
    line(r.label, sh, r.a, r.b, r.gap, r.sig);
  }
  body.append(wrap);
  // a bigger difference called "not measurably different" beside a smaller measurable one needs a reason
  const sigGaps = [[overallGap, w.overall_sig], ...rows.map((r) => [r.gap, r.sig])].filter(([g, s]) => g != null && s && s !== 'ns').map(([g]) => Math.abs(g));
  const oddSig = sigGaps.length && rows.some((r) => r.sig === 'ns' && r.gap != null && Math.abs(r.gap) > Math.min(...sigGaps));
  const missing = (w.missing || []).map((m) => ` ${esc(m.label)} students are left out because NAEP tested too few of them to report an average in ${esc(A.label)}, ${esc(B.label)} or both.`).join('');
  // a rough reweighting: B's group averages, weighted by A's mix of students (only over the groups shown)
  const cov = rows.filter((r) => r.share_a != null && r.b != null);
  const covered = cov.reduce((s, r) => s + r.share_a, 0);
  let mix = '';
  if (covered >= 80 && B.value != null && A.value != null) {
    const adj = cov.reduce((s, r) => s + r.share_a * r.b, 0) / covered;
    mix = ` If ${esc(B.label)}'s students had ${esc(A.label)}'s mix of groups, its average would be roughly <b>${adj.toFixed(0)}</b>, against ${esc(A.label)}'s ${A.value.toFixed(0)} (a rough estimate from the groups shown).`;
    // advanced: the same reweighting as a direct standardization, with the share of the gap it accounts for
    if (t.depth === 'expert' && overallGap) {
      const after = A.value - adj, share = 1 - after / overallGap;
      mix += ` Directly standardized to ${esc(A.label)}'s mix (over ${covered.toFixed(0)}% of its students), the gap goes from ${signed(overallGap, 1)} to ${signed(after, 1)} points${share > 0 && share <= 1 ? `: the mix of students accounts for about ${Math.round(share * 100)}% of it` : ''}. NAEP's tests of each group's gap use standard errors that aren't in this data.`;
    }
  }
  body.append(h(`<div class="legend"><span class="mk"><i class="sw" style="background:${ca};border-radius:50%"></i>${esc(A.label)}</span><span class="mk"><i class="sw" style="background:${cb}"></i>${esc(B.label)}</span></div>
    <p class="bar-note outcome-note">${intro ? 'Each row compares the same kind of students in the two places.' : `Average scores by race/ethnicity, ${w.year}, with NAEP's test of each difference. Under each group: its share of ${esc(A.label)}'s and ${esc(B.label)}'s tested students.`}${mix}</p>
    ${oddSig ? `<div class="bar-note">A bigger difference can be not measurable while a smaller one is: when fewer students of a group were tested, their average is less certain and needs a bigger difference to count.</div>` : ''}
    <div class="bar-note">Groups that make up under 2% of both places' students are left out.${missing} Comparing within groups is fairer, but not the whole story: students in the same group can still differ in income, language and schooling.</div>`));
}

// ---------------------------------------------------------------------------------------------------------------
// Sample size: draw samples of students from a spread like the real one and watch how far each sample's average
// lands from the true average. The funnel narrows with the square root of the sample size. Then NAEP's real sample,
// its reported margin against the simple formula (schools are sampled, not students), and half the sample.
export function samplesizeView(body, t, ctx) {
  const L = t.props.lab;
  const intro = t.depth === 'intro', expert = t.depth === 'expert';
  const st = (t._lab ||= { v: 290, draws: [], seed: 11 });
  const toN = (v) => { const k = 25 * Math.pow(120, v / 1000), u = 10 ** (Math.floor(Math.log10(k)) - 1); return Math.round(k / u) * u; };   // 25 to 3,000 on a log slider, to two figures
  const n = toN(st.v), moe = (k) => 1.96 * L.sd / Math.sqrt(k);
  const r = rng(st.seed + st.draws.length * 7919);
  const draw = (k, times) => { for (let i = 0; i < times; i++) st.draws.push({ n: k, m: L.mean + (L.sd / Math.sqrt(k)) * normal(r) }); };
  // predict, then check (Chance et al. 2004): the square-root law is the surprise
  if (!expert && st.guess === undefined && !document.body.dataset.solo) {   // the gallery (?solo=) shows the tool, not the guess
    const ask = h(`<div class="predict"><p class="gap-head">Before you draw: if you test <b>four times</b> as many students, what happens to the margin of error of their average?</p>
      <div class="controls" role="group" aria-label="Your guess"><button type="button" class="chip" data-g="quarter">It shrinks to a quarter</button>
      <button type="button" class="chip" data-g="half">It halves</button><button type="button" class="chip" data-g="same">It barely changes</button>
      <button type="button" class="chip chip--ghost" data-g="skip">Just draw</button></div></div>`);
    ask.querySelectorAll('[data-g]').forEach((b) => b.addEventListener('click', () => {
      st.guess = b.dataset.g; draw(100, 20); draw(400, 20); ctx.noteDid?.('samples', t.type); ctx.log?.('guess', { guess: st.guess, correct: st.guess === 'skip' ? null : st.guess === 'half', tile: 'simulate:samplesize' }); ctx.rerender();
    }));
    body.append(ask);
    return;
  }
  if (!st.draws.length) { draw(100, 20); draw(400, 20); }
  const ctr = h(`<div class="controls rec-controls"><label>Students in each sample <input type="range" min="0" max="1000" step="1" value="${st.v}" aria-valuetext="${n} students"> <b>${n.toLocaleString()}</b></label>
    <button type="button" class="chip" data-n="1">Draw a sample</button><button type="button" class="chip" data-n="20">Draw 20</button>
    <button type="button" class="chip chip--ghost" data-reset>Start over</button></div>`);
  const range = ctr.querySelector('input');
  range.addEventListener('input', (e) => { st.v = +e.target.value; ctr.querySelector('label b').textContent = toN(st.v).toLocaleString(); });
  range.addEventListener('change', () => ctx.rerender());
  ctr.querySelectorAll('[data-n]').forEach((b) => b.addEventListener('click', () => { draw(n, +b.dataset.n); ctx.noteDid?.('samples', t.type); ctx.rerender(); }));
  ctr.querySelector('[data-reset]').addEventListener('click', () => { st.draws = []; st.seed += 1; ctx.rerender(); });
  body.append(ctr);
  const atN = st.draws.filter((d) => d.n === n), inside = atN.filter((d) => Math.abs(d.m - L.mean) <= moe(n)).length;
  const fb = st.guess && st.guess !== 'skip' ? `${st.guess === 'half' ? 'Right, it halves' : 'It halves'}: the margin shrinks with the square root of the number of students, so four times the students gives half the margin. ` : '';
  body.append(h(`<p class="gap-head">${fb}With <b>${n.toLocaleString()}</b> students, a sample's average lands within <b>±${moe(n).toFixed(1)}</b> points of the true average 95% of the time.${atN.length ? ` Here, ${inside} of your ${atN.length} samples of that size did.` : ''}</p>`));
  const host = document.createElement('div');
  host.className = 'chart';
  host.style.minHeight = '220px';
  body.append(host);
  requestAnimationFrame(() => {
    const W = Math.max(260, host.clientWidth), H = 220, M = { t: 14, r: 14, b: 30, l: 40 };
    const nMax = Math.max(3000, L.n * 1.15), nMin = 25;
    const x = (k) => M.l + Math.log(k / nMin) / Math.log(nMax / nMin) * (W - M.l - M.r);
    const span = moe(nMin) * 1.15, y = (v) => M.t + (1 - (v - (L.mean - span)) / (2 * span)) * (H - M.t - M.b);
    const svg = el('svg', { viewBox: `0 0 ${W} ${H}`, role: 'img', 'aria-label': `Sample averages by sample size. The margin of error shrinks from ±${moe(25).toFixed(0)} points with 25 students to ±${moe(3000).toFixed(1)} with 3,000.` }, host);
    const ks = Array.from({ length: 60 }, (_, i) => nMin * Math.pow(nMax / nMin, i / 59));
    el('path', { d: ks.map((k, i) => `${i ? 'L' : 'M'}${x(k).toFixed(1)},${y(L.mean + moe(k)).toFixed(1)}`).join('') + [...ks].reverse().map((k) => `L${x(k).toFixed(1)},${y(L.mean - moe(k)).toFixed(1)}`).join('') + 'Z', fill: 'var(--series-1)', opacity: 0.12 }, svg);
    el('line', { x1: M.l, x2: W - M.r, y1: y(L.mean), y2: y(L.mean), stroke: 'var(--ink)', 'stroke-width': 1.2 }, svg);
    const tl = el('text', { x: M.l + 6, y: y(L.mean) - 6, 'text-anchor': 'start', class: 'lbl-ink halo' }, svg); tl.textContent = `true average ${L.mean.toFixed(0)}`;
    const step = span > 25 ? 10 : 5;
    for (let v = Math.ceil((L.mean - span) / step) * step; v <= L.mean + span; v += step) {
      svg.prepend(el('line', { x1: M.l, x2: W - M.r, y1: y(v), y2: y(v), stroke: 'var(--grid)' }));
      const tx = el('text', { x: M.l - 6, y: y(v) + 4, 'text-anchor': 'end' }, svg); tx.textContent = v;
    }
    for (const k of [25, 100, 400, 1600].filter((k) => k <= nMax)) { const tx = el('text', { x: x(k), y: H - 10, 'text-anchor': 'middle' }, svg); tx.textContent = k.toLocaleString(); }
    el('line', { x1: x(n), x2: x(n), y1: M.t, y2: H - M.b, stroke: 'var(--ink-2)', 'stroke-dasharray': '2 3' }, svg);
    el('line', { x1: x(L.n), x2: x(L.n), y1: M.t, y2: H - M.b, stroke: 'var(--series-2)', 'stroke-width': 2 }, svg);
    const nl = el('text', { x: x(L.n) - 4, y: M.t + 10, 'text-anchor': 'end', class: 'lbl-ink' }, svg); nl.textContent = `NAEP: ${L.n.toLocaleString()}`;
    // the shading is a simple random sample; NAEP samples whole schools, so its real margin is wider: draw it on NAEP's line
    if (L.se) {
      const rm = 1.96 * L.se;
      el('line', { x1: x(L.n), x2: x(L.n), y1: y(L.mean + rm), y2: y(L.mean - rm), stroke: 'var(--series-2)', 'stroke-width': 6, 'stroke-linecap': 'round' }, svg);
      const rl = el('text', { x: x(L.n) - 8, y: y(L.mean + rm) - 6, 'text-anchor': 'end', class: 'lbl-ink halo' }, svg); rl.textContent = `NAEP's real margin ±${rm.toFixed(1)}`;
    }
    const jr = rng(5);
    for (const d of st.draws.slice(-600)) el('circle', { cx: x(d.n) + (jr() - 0.5) * 6, cy: Math.max(M.t, Math.min(H - M.b, y(d.m))), r: 2.6, fill: 'var(--series-1)', opacity: 0.8 }, svg);
  });
  const simple = moe(L.n), reported = L.se ? 1.96 * L.se : null, half = Math.round(L.n / 2);
  const deff = L.se ? (L.se / (L.sd / Math.sqrt(L.n))) ** 2 : null;
  const real = reported ? `NAEP tested <b>${L.n.toLocaleString()}</b> students in ${esc(L.place)} in ${L.year}. A simple random sample that size would give ±${simple.toFixed(1)}; NAEP reports <b>±${reported.toFixed(1)}</b>, because it samples whole schools, and students in the same school tend to score alike.${expert && deff ? ` Design effect about ${deff.toFixed(1)}.` : ''}` : '';
  const halfS = reported ? ` With half as many students (${half.toLocaleString()}), the margin would be about ±${(reported * Math.SQRT2).toFixed(1)}: 1.4 times wider, so smaller differences would stop counting as real.` : '';
  body.append(h(`<p class="bar-note outcome-note">${real}${intro ? '' : halfS}</p>
    <div class="bar-note">Each dot is one simulated sample's average, drawn from students who spread out like ${esc(L.place)}'s (standard deviation ${L.sd.toFixed(0)}) around an average of ${L.mean.toFixed(0)}. Shaded: where 95% of sample averages land at each sample size if students were picked one by one.${L.se ? ` The thick bar on NAEP's line is its real margin, wider than the shading because NAEP picks whole schools.` : ''}</div>`));
}

// the numbers behind each version, as rows (first row = headers), or null
export function versionRows(t) {
  const p = t.props || {};
  if (t.preset === 'context' && p.context) {
    const c = p.context, r = [['yardstick', 'scale points'], ['change', c.diff], ['margin of error of the change', c.margin], ['student standard deviation', c.sd]];
    if (c.cuts) r.push(['Basic to Proficient', c.cuts[1] - c.cuts[0]]);
    return r;
  }
  if (t.preset === 'steps' && p.series) {
    const sig = new Map((p.steps || []).map((s) => [`${s.juris}|${s.from}|${s.to}`, s.sig]));
    const r = [['series', 'from', 'to', 'change', "NAEP's test"]];
    for (const s of p.series) { const P = s.points.filter((pt) => pt.value != null); P.slice(1).forEach((b, i) => r.push([s.label, P[i].year, b.year, b.value - P[i].value, sig.get(`${s.key}|${P[i].year}|${b.year}`) || ''])); }
    return r;
  }
  if (t.preset === 'cuts' && p.cuts) {
    const c = p.cuts;
    return [['measure', 'score'], ['10th percentile', c.pct.p10], ['25th percentile', c.pct.p25], ['50th percentile', c.pct.p50], ['75th percentile', c.pct.p75], ['90th percentile', c.pct.p90],
      ['average', c.mean ?? ''], ['Basic cut score', c.basic], ['Proficient cut score', c.proficient]];
  }
  if (t.preset === 'within' && p.within) {
    const w = p.within, r = [['group', w.a.label, w.b.label, 'gap', "NAEP's test", `share of ${w.a.label}`, `share of ${w.b.label}`]];
    r.push(['All students', w.a.value, w.b.value, w.a.value != null && w.b.value != null ? w.a.value - w.b.value : '', w.overall_sig || '', '', '']);
    for (const g of w.rows) r.push([g.label, g.a, g.b, g.gap, g.sig || '', g.share_a ?? '', g.share_b ?? '']);
    return r;
  }
  if (t.preset === 'samplesize' && p.lab) {
    const L = p.lab;
    return [['measure', 'value'], ['students tested', L.n], ['average', L.mean], ['student standard deviation', L.sd], ['standard error reported', L.se ?? ''],
      ['margin, simple formula', 1.96 * L.sd / Math.sqrt(L.n)], ['margin reported', L.se ? 1.96 * L.se : '']];
  }
  return null;
}
