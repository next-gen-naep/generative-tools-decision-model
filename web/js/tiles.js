// One renderer per tile type. Each gets (body, tile, ctx) and draws from tile.props
// using tile.preset and tile.toggles. Presets switch client-side: all the data each
// preset needs is already in the spec.
import { lineChart, stateMap, slopeChart, gapChart, spreadChart, fmt, sgn, showTip, hideTip, el, inkOn } from './charts.js';
import { uncertainty, simulate, districts } from './advanced.js';
import { contextView, stepsView, cutsView, withinView, versionRows } from './versions.js';

const h = (html) => { const t = document.createElement('template'); t.innerHTML = html.trim(); return t.content; };
const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const gauss = () => { let u = 0, v = 0; while (!u) u = Math.random(); while (!v) v = Math.random(); return Math.sqrt(-2 * Math.log(u)) * Math.cos(2 * Math.PI * v); };
const Phi = (z) => 0.5 * (1 + Math.sign(z) * Math.sqrt(1 - Math.exp(-2 * z * z / Math.PI)));  // close normal CDF approximation

// Plausible lines (hypothetical outcome plots): each frame redraws the focus series once within its standard errors,
// so a reader sees how much the line could move by sampling alone (Hullman et al. 2015; Kale et al. 2019). Paused by
// default; with reduced motion it steps one line per click.
function hopsControls(body, host, pts, color, onPlay, autoplay) {
  const reduce = window.matchMedia?.('(prefers-reduced-motion: reduce)').matches;
  const ctr = h(`<div class="controls hops-ctl"><button type="button" class="chip" data-hops>${reduce ? 'Show a plausible line' : 'Play plausible lines'}</button>
    <span class="muted" data-note>What else could NAEP have found with a different sample of students?</span></div>`);
  const btn = ctr.querySelector('[data-hops]'), note = ctr.querySelector('[data-note]');
  let timer = null, n = 0;
  const stop = () => { clearInterval(timer); timer = null; btn.textContent = reduce ? 'Show another' : 'Play plausible lines'; };
  const draw = () => {
    const c = host._chart;
    if (!c || !host.isConnected) { stop(); return; }
    let g = c.svg.querySelector('g.hops');
    if (!g) g = el('g', { class: 'hops', 'pointer-events': 'none' }, c.svg);
    g.replaceChildren();
    const v = pts.map((pt) => [c.x(pt.year), c.yS(pt.value + pt.se * gauss())]);
    el('path', { d: v.map(([a, b], i) => `${i ? 'L' : 'M'}${a.toFixed(1)},${b.toFixed(1)}`).join(''), fill: 'none', stroke: color, 'stroke-width': 2.5, 'stroke-dasharray': '6 3' }, g);
    for (const [a, b] of v) el('circle', { cx: a, cy: b, r: 3, fill: color }, g);
    n += 1;
    note.textContent = `Plausible line ${n} (dashed): one result NAEP could have found with a different sample. If lines like this often reverse the change, the change isn't measurable.`;
  };
  btn.addEventListener('click', () => {
    onPlay?.();
    if (reduce) { draw(); btn.textContent = 'Show another'; return; }
    if (timer) { stop(); return; }
    draw(); timer = setInterval(draw, 650); btn.textContent = 'Pause';
  });
  body.append(ctr);
  // a doubter's claimed change: the lines start by themselves (never with reduced motion; Pause stops them)
  if (autoplay && !reduce) requestAnimationFrame(() => { if (!timer) { draw(); timer = setInterval(draw, 650); btn.textContent = 'Pause'; } });
}

const SIG_WORD = { higher: 'higher', lower: 'lower', ns: 'not measurably different' };
// advanced: the 90th–10th spread then and now for each place, with the standard deviation it implies if scores are
// roughly normal (SD ≈ (P90 − P10) / 2.563); NAEP's own tests of percentiles aren't in this data
function spreadStats(p, y0) {
  const parts = p.places.map((pl) => {
    const a = pl.points.find((q) => q.year === y0), b = pl.points.find((q) => q.year === p.latest);
    if (a?.p10 == null || a?.p90 == null || b?.p10 == null || b?.p90 == null) return null;
    const s0 = a.p90 - a.p10, s1 = b.p90 - b.p10;
    return `${esc(pl.label)}: ${s0.toFixed(1)} in ${y0} to ${s1.toFixed(1)} in ${p.latest} (${sgn(s1 - s0, 1)}; standard deviation about ${(s0 / 2.563).toFixed(1)} to ${(s1 / 2.563).toFixed(1)})`;
  }).filter(Boolean);
  return parts.length ? `Spread from the 10th to the 90th percentile, in points. ${parts.join('. ')}. The standard deviation assumes roughly normal scores, and NAEP's tests of percentile changes aren't in this data.` : '';
}

export const RENDERERS = {
  uncertainty, simulate, districts,
  answer(body, t) {
    const p = t.props;
    const txt = p[t.preset] || p.plain;
    if (p.guard?.length) body.append(h(`<div class="answer-guard">${p.guard.map((g) => `<p>${esc(g)}</p>`).join('')}</div>`));
    body.append(h(`<p class="answer-text${txt.length > 260 ? ' is-long' : ''}">${esc(txt)}</p>${p.context ? `<p class="answer-context">${esc(p.context)}</p>` : ''}` +
      `${p.meaning ? `<p class="answer-meaning">${esc(p.meaning)}</p>` : ''}${p.checked ? `<p class="answer-checked">${esc(p.checked)}</p>` : ''}`));
    // advanced: the same answer in statistical terms, under the plain one (standard errors, the test's verdict)
    if (t.depth === 'expert' && t.preset !== 'technical' && p.technical && p.technical !== txt) body.append(h(`<p class="answer-tech"><b>In statistical terms:</b> ${esc(p.technical)}</p>`));
  },

  keystat(body, t, ctx) {
    const p = t.props;
    const spec = ctx?.spec;
    if (p.guess && spec && !spec._guessed) {
      // predict, then see (Kim, Reinecke & Hullman 2017); "Just show me" is always one click away
      body.append(h(`<div class="kpi"><div class="kpi-label">${esc(p.label)}<br>${esc(p.place)}</div>
        <p class="guess-q">Before you look: since ${p.ref_year}, did this go up, go down, or stay about the same?</p>
        <div class="fups guess-opts"><button type="button" class="chip" data-g="up">Went up</button><button type="button" class="chip" data-g="down">Went down</button>
        <button type="button" class="chip" data-g="same">About the same</button><button type="button" class="chip chip--ghost" data-g="skipped">Just show me</button></div></div>`));
      body.querySelectorAll('[data-g]').forEach((b) => b.addEventListener('click', () => {
        const g = b.dataset.g, actual = p.sig === 'higher' ? 'up' : p.sig === 'lower' ? 'down' : 'same';
        spec._guessed = g;
        ctx.log?.('guess', { guess: g, correct: g === 'skipped' ? null : g === actual });
        if (g !== 'skipped') ctx.noteGuess?.(g === actual);
        ctx.rerenderAll();
      }));
      return;
    }
    if (t.preset === 'context' && p.context) { contextView(body, t, ctx); return; }
    let delta = '';
    if (t.preset === 'change' && p.ref_value !== null && p.value !== null && p.ref_year !== p.year) {
      const d = p.value - p.ref_value;
      const cls = p.sig === 'higher' ? 'up' : p.sig === 'lower' ? 'down' : '';
      const arrow = p.sig === 'higher' ? '▲' : p.sig === 'lower' ? '▼' : '≈';
      const note = p.sig === 'ns' ? '<span class="ns">not a measurable change</span>' : p.sig ? '<span>a measurable change</span>' : '<span class="ns">not tested</span>';
      delta = `<div class="delta ${cls}"><b>${arrow} ${d > 0 ? '+' : d < 0 ? '−' : ''}${t.unit === '%' ? Math.round(Math.abs(d)) + ' pts' : Math.abs(d).toFixed(1)}</b> since ${p.ref_year} · ${note}</div>`;
    }
    let feedback = '';
    if (p.guess && spec && spec._guessed && spec._guessed !== 'skipped') {
      const actual = p.sig === 'higher' ? 'up' : p.sig === 'lower' ? 'down' : 'same';
      const said = { up: 'it went up', down: 'it went down', same: 'it stayed about the same' };
      feedback = `<p class="guess-fb">You guessed ${said[spec._guessed]}. ${spec._guessed === actual ? 'Right' : 'Not quite'}: ${
        actual === 'same' ? 'NAEP finds no measurable change' : `NAEP finds a measurable ${actual === 'up' ? 'rise' : 'drop'}`}.</p>`;
    }
    // the margin of error sits beside the number, so the figure is never read as exact
    const moe = p.se ? `<span class="kpi-moe" title="margin of error">±${(1.96 * p.se).toFixed(1)}</span>` : '';
    body.append(h(`<div class="kpi"><div class="kpi-value">${fmt(p.value, t.unit)}${moe}</div>
      <div class="kpi-label">${esc(p.label)}<br>${esc(p.place)}, ${p.year}</div>${delta}${feedback}</div>`));
  },

  trend(body, t, ctx) {
    const p = t.props;
    const state = (t._ui ||= {
      hidden: new Set(p.show ? p.series.map((s) => s.key).filter((k) => !p.show.includes(k)) : []),
      from: p.years[0],
    });
    const mode = t.preset;
    if (mode === 'steps') { stepsView(body, t, ctx); return; }
    const interactive = mode !== 'glance' && mode !== 'slope';
    if (mode === 'slope') {
      const ctr = h(`<div class="controls"><label>Compare <select>${p.years.slice(0, -1).map((y) => `<option ${y === state.from ? 'selected' : ''}>${y}</option>`).join('')}</select></label> with ${p.latest}</div>`);
      ctr.querySelector('select').addEventListener('change', (e) => { state.from = +e.target.value; ctx.rerender(); });
      body.append(ctr);
      const host = document.createElement('div');
      host.className = 'chart';
      body.append(host);
      const series = p.series.filter((s) => !state.hidden.has(s.key)).map((s) => ({ ...s, color: ctx.color(s.key), national: s.key === 'NP' || s.key === 'NT' }));
      requestAnimationFrame(() => slopeChart(host, { series, unit: t.unit, from: state.from, to: p.latest, focus: p.focus }));
      // the verdict in words, from NAEP's own test of each start year against the latest
      const said = series.map((s) => {
        const a = s.points.find((pt) => pt.year === state.from), b = s.points.find((pt) => pt.year === p.latest);
        if (a?.value == null || b?.value == null) return '';
        const d = b.value - a.value, v = a.latest_vs === 'ns' ? 'not a measurable change' : a.latest_vs ? `a measurable ${d > 0 ? 'rise' : 'drop'}` : 'not tested';
        return `<li><b>${esc(s.label)}</b>: ${d >= 0 ? '+' : '−'}${fmt(Math.abs(d), t.unit)}, ${v}</li>`;
      }).filter(Boolean);
      body.append(h(`${said.length ? `<ul class="prob-list">${said.join('')}</ul>` : ''}<div class="bar-note">Change from ${state.from} to ${p.latest}, with NAEP's test of whether each change is real.</div>`));
      return;
    }
    if (interactive) {
      const ctr = h(`<div class="controls"><label>From <select>${p.years.slice(0, -1).map((y) => `<option ${y === state.from ? 'selected' : ''}>${y}</option>`).join('')}</select></label> to ${p.latest}${
        t.axis_controls ? ` <label class="toggle"><input type="checkbox" data-zero ${state.zero ? 'checked' : ''}> Axis from zero</label>` : ''}</div>`);
      ctr.querySelector('select').addEventListener('change', (e) => { state.from = +e.target.value; ctx.rerender(); });
      ctr.querySelector('[data-zero]')?.addEventListener('change', (e) => { state.zero = e.target.checked; ctx.rerender(); });
      body.append(ctr);
    } else if (mode === 'glance') {
      // the quick look keeps one control: the whole scale, to see a change against it
      const ctr = h(`<div class="controls"><label class="toggle"><input type="checkbox" data-zero ${state.zero ? 'checked' : ''}> Axis from zero</label></div>`);
      ctr.querySelector('[data-zero]').addEventListener('change', (e) => { state.zero = e.target.checked; ctx.rerender(); });
      body.append(ctr);
    }
    const host = document.createElement('div');
    host.className = 'chart chart--trend';
    if (mode === 'glance' && state.zero) host.style.height = '200px';   // the whole scale needs room to show how small the change is
    body.append(host);
    const series = p.series.map((s) => ({ ...s, color: ctx.color(s.key), national: s.key === 'NP' || s.key === 'NT',
      points: s.points.filter((pt) => pt.year >= state.from) }));
    const showSig = mode === 'rigorous' || t.toggles.show_significance;
    const unc = p.unc || {};
    const fs = series.find((x) => x.key === p.focus) || series[0];
    const hopsPts = unc.hops && interactive && fs && !state.hidden.has(fs.key) ? fs.points.filter((pt) => pt.value !== null && pt.se) : [];
    const baseline = unc.baseline && unc.baseline.from >= state.from && !state.hidden.has(unc.baseline.place) ? unc.baseline : null;
    const fpts = fs && !state.hidden.has(fs.key) ? fs.points.filter((pt) => pt.value !== null) : [];
    const diff = t.marks === 'difference' && fpts.length >= 2
      ? { y0: fpts[0].year, v0: fpts[0].value, y1: fpts.at(-1).year, v1: fpts.at(-1).value } : null;
    requestAnimationFrame(() => lineChart(host, {
      series, unit: t.unit, focus: p.focus, mode, latest: p.latest, hidden: state.hidden,
      significance: t.toggles.show_significance, covid: t.toggles.annotate_pandemic, band: t.toggles.show_band,
      baseline, hopsRange: hopsPts.flatMap((pt) => [pt.value - 2.6 * pt.se, pt.value + 2.6 * pt.se]),
      values: t.marks === 'values', diff, zero: !!state.zero,
      aria: `${t.stat_label} by year`,
    }));
    if (mode === 'compare' && series.length === 1) body.append(h(`<div class="bar-note">Only one ${p.dimension === 'groups' ? 'group' : 'place'} here; ask about another to compare them over time.</div>`));
    // readers who take the numbers as exact: a countable sentence first (Garcia-Retamero et al. 2012)
    if (unc.freq) body.prepend(h(`<p class="bar-note freq-note">${esc(unc.freq)}</p>`));
    if (hopsPts.length >= 2) hopsControls(body, host, hopsPts, fs.color, () => ctx.noteDid?.('hops', t.type), unc.autoplay);
    if (unc.numbers) body.append(h(`<div class="bar-note">Change ${sgn(unc.numbers.diff, 1)}, standard error ${unc.numbers.se.toFixed(2)}, z = ${unc.numbers.z.toFixed(2)} (|z| above 1.96 is significant at the 5% level).</div>`));
    if (baseline) body.append(h(`<div class="bar-note">Shaded box: results within the margin of error of ${baseline.from} (±${baseline.margin.toFixed(1)}${t.unit === '%' ? ' points' : ''}). A later result inside it is not a measurable change from ${baseline.from}; it is not "no change" either.</div>`));
    if (p.axis_note && !state.zero) {
      const all = series.flatMap((s) => s.points.map((pt) => pt.value)).filter((v) => v !== null && v !== undefined);
      if (all.length) body.append(h(`<div class="bar-note">The vertical axis is zoomed to the data (about ${Math.floor(Math.min(...all))} to ${Math.ceil(Math.max(...all))}${t.unit === '%' ? '%' : ''}); on NAEP's ${t.unit === '%' ? '0–100%' : '0–500'} scale these changes would look much smaller.</div>`));
    }
    if (series.length > 1 || showSig) {
      const leg = document.createElement('div');
      leg.className = 'legend';
      if (series.length > 1) {
        for (const s of series) {
          const b = h(`<button type="button" aria-pressed="${!state.hidden.has(s.key)}"><i class="sw" style="background:${s.color}"></i>${esc(s.label)}</button>`).firstChild;
          if (interactive) b.addEventListener('click', () => { state.hidden.has(s.key) ? state.hidden.delete(s.key) : state.hidden.add(s.key); ctx.rerender(); });
          else b.disabled = true;
          leg.append(b);
        }
      }
      if (showSig) {
        leg.append(h(`<span class="mk"><svg width="14" height="14"><circle cx="7" cy="7" r="3" fill="var(--ink-2)"/><circle cx="7" cy="7" r="6" fill="none" stroke="var(--ink-2)" stroke-width="1.3"/></svg>${p.latest}, the year the others are tested against</span><span class="mk"><svg width="10" height="10"><circle cx="5" cy="5" r="4" fill="var(--ink-2)"/></svg>measurably different from ${p.latest}</span>
          <span class="mk"><svg width="10" height="10"><circle cx="5" cy="5" r="3.5" fill="none" stroke="var(--ink-2)" stroke-width="1.5"/></svg>not measurably different</span>`));
      }
      body.append(leg);
    }
  },

  compare(body, t, ctx) {
    const p = t.props;
    let items = [...p.items];
    const sorted = t.preset === 'ranked' || t.preset === 'significance';
    if (sorted) items.sort((a, b) => (b.value ?? -1) - (a.value ?? -1));
    const vals = items.filter((i) => i.value !== null).map((i) => i.value);
    const max = Math.max(...vals), min = Math.min(...vals);
    const floor = 0;  // lengths compare fairly only from zero; a cut axis made a 2-point tie look like a third of the bar
    const wrap = document.createElement('div');
    wrap.className = 'bars';
    const sigMode = t.preset === 'significance';
    if (t.preset === 'dots' || t.preset === 'difference') {
      body.append(compareAlt(items, t, p, ctx));
      return;
    }
    const ranked = t.preset === 'ranked';   // the ranked version numbers each place, so it says more than sorted bars
    for (const [ri, it] of items.entries()) {
      const isFocus = it.key === p.focus;
      const w = it.value === null ? 0 : ((it.value - floor) / (max - floor)) * 100;
      const color = p.dimension === 'places' ? ctx.color(it.key) : isFocus ? 'var(--series-1)' : 'var(--seq-250)';
      const sig = sigMode && !isFocus && it.sig ? `<span class="sig-tag ${it.sig === 'higher' ? 'hi' : it.sig === 'lower' ? 'lo' : ''}">${it.sig === 'higher' ? '▲' : it.sig === 'lower' ? '▼' : '='}</span>` : '';
      const row = h(`<div class="bar-row ${isFocus ? 'focus' : ''}"><span class="name" title="${esc(it.label)}">${ranked && it.value !== null ? `<span class="rank-no">${ri + 1}</span>` : ''}${esc(it.label)}</span>
        <div class="bar-track"><div class="bar-fill" style="width:${w.toFixed(1)}%;background:${color}"></div></div>
        <span class="bar-val">${fmt(it.value, t.unit, true)}${sig}</span></div>`).firstChild;
      row.addEventListener('pointermove', (e) => showTip(`<b>${esc(it.label)}</b><div class="tt-row"><span>${p.year}</span><span>${fmt(it.value, t.unit, true)}</span></div>` +
        (!isFocus && it.sig ? `<div>${SIG_WORD[it.sig]} than ${esc(p.focus_label)}</div>` : ''), e.clientX, e.clientY));
      row.addEventListener('pointerleave', hideTip);
      wrap.append(row);
    }
    body.append(wrap);
    const axisNote = t.unit === '%' ? '' : ' Bars start at zero, so small differences look small.';
    const where = p.dimension === 'groups' ? `${esc(p.place)}, ` : '';
    body.append(h(`<div class="bar-note">${sorted ? 'Sorted by value, highest first. ' : ''}${ranked ? "The numbers are each place's position by its average; places NAEP's test can't tell apart could trade places. " : ''}${where}${p.year}.${axisNote}${sigMode ? ` ▲▼ measurably higher/lower than ${esc(p.focus_label)}; = not measurably different.` : ''}</div>`));
  },

  map(body, t, ctx) {
    const host = document.createElement('div');
    host.className = 'chart';
    host.style.display = 'flex'; host.style.flexDirection = 'column';
    body.append(host);
    stateMap(host, { ...t.props, unit: t.unit, mode: t.preset, onPick: ctx.addPlace });
    const note = t.preset === 'change' ? `Change from ${t.props.ref_year} to ${t.props.year}.` : `${t.props.year}.`;
    const tested = (t.props.states || []).some((s) => s.shade?.[t.preset]);   // shaded by NAEP's verdicts (server/mapshade.py)
    const sig = !tested ? 'Differences between states are not tested for significance here.'
      : t.preset === 'vs_state' ? `Shades show NAEP's test of each state against ${esc(t.props.focus_label)}.`
      : t.preset === 'change' ? "Shades show NAEP's test of each state's change."
      : "Shades show NAEP's test of each state against the nation.";
    body.append(h(`<div class="bar-note">${note} ${sig} Click a state, or move to it with the arrow keys and press Enter, to add it to the comparison.</div>`));
    const st = (t.props.states || []).filter((s) => s.value != null && s.se);
    if (t.depth === 'expert' && st.length > 5 && t.preset !== 'rank') {
      // the advanced note for the shaded views: how big a difference has to be, and how many NAEP's test calls real
      const chg = t.preset === 'change';
      const me = st.map((s) => 1.96 * (chg ? Math.hypot(s.se, s.ref_se || 0) : Math.hypot(s.se, t.props.national?.se || 0))).sort((a, b) => a - b);
      const shaded = st.map((s) => s.shade?.[t.preset]?.sig).filter(Boolean), real = shaded.filter((x) => x !== 'ns').length;
      body.append(h(`<p class="bar-note">Margins of error for ${chg ? `each state's change since ${t.props.ref_year}` : "each state's difference from the nation"} run from ±${me[0].toFixed(1)} to ±${me.at(-1).toFixed(1)} points (±1.96 standard errors). ${shaded.length ? `NAEP's own test calls ${real} of ${shaded.length} ${chg ? 'changes' : 'differences'} real; the shading follows that test, which also accounts for how the samples overlap.` : ''} Hover a state for its score and standard error.</p>`));
    }
    if (t.depth === 'expert' && st.length > 5 && t.preset === 'rank') {
      const ses = st.map((s) => s.se).sort((a, b) => a - b), med = ses[Math.floor(ses.length / 2)];
      const top = [...st].sort((a, b) => b.value - a.value), lead = top[0];
      const tied = top.filter((s) => s !== lead && lead.value - s.value < 1.96 * Math.sqrt(lead.se ** 2 + s.se ** 2)).length;
      body.append(h(`<p class="bar-note">State margins of error run from ±${(1.96 * ses[0]).toFixed(1)} to ±${(1.96 * ses.at(-1)).toFixed(1)} points. Two states with typical standard errors (${med.toFixed(1)}) need to differ by about ${(1.96 * Math.SQRT2 * med).toFixed(1)} points before the difference is likely to be real. By that rough rule, ${tied} state${tied === 1 ? '' : 's'} can't be told apart from ${esc(lead.label)} at the top. Hover a state for its score and standard error; for NAEP's own tests, shade by the nation or open the ranking's uncertainty view.</p>`));
    }
  },

  gap(body, t, ctx) {
    const p = t.props;
    if (p.cut_warn) {
      const w = h(`<div class="bar-note cut-warn">This gap is in the percent of students above a cut score. Gaps measured that way can shrink or grow just because of where the cut sits, even when the score gap doesn't move. <button type="button" class="chip">Show the gap in average scores</button></div>`);
      w.querySelector('button').addEventListener('click', () => ctx.refine?.({ stat: 'mean' }));
      body.append(w);
    }
    const hd = p.headline;
    const verdict = { wider: 'measurably wider than', narrower: 'measurably narrower than', ns: 'not measurably different from' }[hd.sig] || 'compared with';
    const unitWord = t.unit === '%' ? ' pts' : hd.now !== null && Math.abs(Math.round(hd.now)) === 1 ? ' point' : ' points';
    const where = p.dimension === 'groups' ? ` in ${esc(p.place)}` : '';
    const intro = t.depth === 'intro', expert = t.depth === 'expert';
    const nowPt = p.points.find((q) => q.year === p.latest), mo = (pt) => (pt?.gap_se ? ` ± ${(1.96 * pt.gap_se).toFixed(1)}` : '');
    body.append(h(`<p class="gap-head"><b>${hd.now === null ? '‡' : hd.now.toFixed(0) + unitWord}</b>${expert ? mo(nowPt) : ''} between ${esc(p.a.label)} and ${esc(p.b.label)}${where} in ${p.latest},
      ${verdict} ${hd.then === null ? '‡' : hd.then.toFixed(0)} in ${p.ref}.</p>`));
    // the headline tests one pair of years; say so when other years tell a different story
    const others = p.points.filter((q) => q.year !== p.latest && q.year !== p.ref && q.latest_vs);
    const wider = others.filter((q) => q.latest_vs === 'wider').length, narrower = others.filter((q) => q.latest_vs === 'narrower').length;
    const yrs = (n) => `${n} of the ${others.length} other years`;
    const but = hd.sig !== 'ns' ? '' : wider > others.length / 2 ? ` But the ${p.latest} gap is measurably wider than in ${yrs(wider)}, so it has grown recently even though it is close to its ${p.ref} size.`
      : narrower > others.length / 2 ? ` But the ${p.latest} gap is measurably narrower than in ${yrs(narrower)}, so it has shrunk recently even though it is close to its ${p.ref} size.` : '';
    if (intro && hd.sig) body.append(h(`<p class="bar-note">${hd.sig === 'ns' ? `In plain words: NAEP can't be sure the gap is different now than in ${p.ref}. A difference this small could come from which students happened to be tested.${but}`
      : `In plain words: the gap really did ${hd.sig === 'wider' ? 'grow' : 'shrink'} since ${p.ref}. Check which group moved: a gap can shrink because the higher group fell.`}</p>`));
    else if (but) body.append(h(`<p class="bar-note">${but.trim()}</p>`));
    const host = document.createElement('div');
    host.className = 'chart';
    host.style.minHeight = '170px';
    body.append(host);
    // student groups take the third and fourth colors, so they never share a color with a place elsewhere in the answer
    const colorA = p.dimension === 'places' ? ctx.color(p.a.key) : 'var(--series-3)';
    const colorB = p.dimension === 'places' ? ctx.color(p.b.key) : 'var(--series-4)';
    requestAnimationFrame(() => gapChart(host, { ...p, mode: t.preset, unit: t.unit, colorA, colorB, band: expert }));
    const leg = t.preset === 'dumbbell'
      ? `<span class="mk"><i class="sw" style="background:${colorA}"></i>${esc(p.a.label)}</span><span class="mk"><i class="sw" style="background:${colorB}"></i>${esc(p.b.label)}</span>`
      : t.preset === 'bars'
      ? `<span class="mk"><i class="sw" style="background:var(--seq-700)"></i>${p.latest}, the year the others are tested against</span><span class="mk"><i class="sw" style="background:var(--seq-400)"></i>gap measurably different from ${p.latest}</span><span class="mk"><i class="sw" style="background:var(--surface);outline:1.5px dashed var(--seq-400);outline-offset:-1.5px"></i>not measurably different</span>`
      : `<span class="mk"><svg width="14" height="14"><circle cx="7" cy="7" r="3" fill="var(--ink-2)"/><circle cx="7" cy="7" r="6" fill="none" stroke="var(--ink-2)" stroke-width="1.3"/></svg>${p.latest}, the year the others are tested against</span><span class="mk"><svg width="10" height="10"><circle cx="5" cy="5" r="4" fill="var(--ink-2)"/></svg>gap measurably different from ${p.latest}</span><span class="mk"><svg width="10" height="10"><circle cx="5" cy="5" r="3.5" fill="none" stroke="var(--ink-2)" stroke-width="1.5"/></svg>not measurably different</span>`;
    const bandLeg = expert && t.preset === 'line' && p.points.some((q) => q.gap_se) ? '<span class="mk"><i class="sw-range"></i>margin of error of each year\'s gap</span>' : '';
    body.append(h(`<div class="legend">${leg}${bandLeg}</div><div class="bar-note">Gap = ${esc(p.a.label)} minus ${esc(p.b.label)}. Whether the gap changed is tested by the NAEP Data Service.${expert ? ` Margins combine both groups' standard errors (±1.96 × √(SE₁² + SE₂²)); NAEP's own test of the change also accounts for how the samples overlap, so use the marks, not the margins, to judge change.` : ''}</div>`));
  },

  distribution(body, t, ctx) {
    const p = t.props;
    const host = document.createElement('div');
    host.className = 'chart';
    body.append(host);
    if (t.preset === 'change') {
      // the change at each percentile since the first year: did low performers fall further behind?
      const y0 = p.years[0], names = { p10: '10th', p25: '25th', p50: 'Median', p75: '75th', p90: '90th' };
      const rows = p.places.map((pl) => {
        const a = pl.points.find((pt) => pt.year === y0), b = pl.points.find((pt) => pt.year === p.latest);
        return { pl, d: p.percentiles.map((k) => (a?.[k] != null && b?.[k] != null ? b[k] - a[k] : null)) };
      }).filter((r) => r.d.some((v) => v != null));
      const span = Math.max(6, ...rows.flatMap((r) => r.d.filter((v) => v != null).map(Math.abs))) * 1.05;
      Object.assign(host.style, { minHeight: '0', flex: 'none' });   // sized by its rows, not stretched to the tile
      requestAnimationFrame(() => {
      const W = Math.max(280, Math.min(760, host.clientWidth || 420)), lab = 58, val = 42, rowH = 20, gapH = 26;
      const x = (v) => lab + val + (v + span) / (2 * span) * (W - lab - 2 * val);
      const H = rows.length * (p.percentiles.length * rowH + gapH) + 18;
      const svg = el('svg', { viewBox: `0 0 ${W} ${H}`, role: 'img', 'aria-label': `Change at each percentile from ${y0} to ${p.latest}` }, host);
      Object.assign(svg.style, { width: `${W}px`, maxWidth: '100%', height: 'auto' });
      let yy = 0;
      for (const r of rows) {
        const tt = el('text', { x: 0, y: yy + 14, class: 'lbl-strong' }, svg); tt.textContent = r.pl.label;
        yy += gapH - 4;
        el('line', { x1: x(0), x2: x(0), y1: yy - 2, y2: yy + p.percentiles.length * rowH, stroke: 'var(--axis)' }, svg);
        p.percentiles.forEach((k, i) => {
          const v = r.d[i], cy = yy + i * rowH + rowH / 2;
          const n = el('text', { x: lab - 8, y: cy + 4, 'text-anchor': 'end', class: 'lbl-ink' }, svg); n.textContent = names[k];
          if (v == null) return;
          el('rect', { x: Math.min(x(0), x(v)), y: cy - 6, width: Math.max(1.5, Math.abs(x(v) - x(0))), height: 12, rx: 2,
            fill: v < 0 ? 'var(--div-neg)' : 'var(--div-pos)' }, svg);
          const vt = el('text', { x: v < 0 ? x(v) - 4 : x(v) + 4, y: cy + 4, 'text-anchor': v < 0 ? 'end' : 'start', class: 'lbl-ink' }, svg);
          vt.textContent = `${v > 0 ? '+' : v < 0 ? '−' : ''}${Math.abs(v).toFixed(1)}`;
        });
        yy += p.percentiles.length * rowH + 4;
      }
      const ax = el('text', { x: x(0), y: H - 2, 'text-anchor': 'middle', class: 'lbl-ink' }, svg); ax.textContent = `no change since ${y0}`;
      });
      const f = rows[0], sg = (v) => `${v > 0 ? '+' : v < 0 ? '−' : ''}${Math.abs(v).toFixed(1)}`;
      const lo = f?.d[0], hi = f?.d.at(-1);
      const said = lo != null && hi != null ? (lo < hi - 2 ? `In ${esc(f.pl.label)}, low performers (10th percentile) changed by ${sg(lo)} and high performers (90th) by ${sg(hi)}: in these numbers the bottom lost more ground, so the spread looks wider, but these changes weren't tested for significance.`
        : hi < lo - 2 ? `In ${esc(f.pl.label)}, high performers (90th percentile) changed by ${sg(hi)} and low performers (10th) by ${sg(lo)}: in these numbers the top lost more ground, so the spread looks narrower, but these changes weren't tested for significance.`
        : `In ${esc(f.pl.label)}, low and high performers changed by about the same amount.`) : '';
      body.append(h(`<p class="gap-head">${said}</p><div class="bar-note">Change in each percentile's score from ${y0} to ${p.latest}. NAEP's tests of percentile changes aren't shown here, so treat changes of a few points with care.</div>`));
      if (t.depth === 'expert') body.append(h(`<div class="bar-note">${spreadStats(p, y0)}</div>`));
    } else if (t.preset === 'trend') {
      const focus = p.places[0];
      // the lightest line still meets 3:1 against the card (WCAG 1.4.11)
      const shades = { p90: 'var(--seq-700)', p75: 'var(--seq-600)', p50: 'var(--seq-500)', p25: 'var(--seq-400)', p10: 'var(--seq-350)' };
      const names = { p90: '90th', p75: '75th', p50: 'Median', p25: '25th', p10: '10th' };
      const series = ['p90', 'p75', 'p50', 'p25', 'p10'].map((k) => ({ key: k, label: names[k], color: shades[k],
        points: focus.points.map((pt) => ({ year: pt.year, value: pt[k] ?? null })) }));
      requestAnimationFrame(() => lineChart(host, { series, unit: '', focus: 'p50', mode: 'explore', latest: p.latest, aria: 'Percentiles over time', direct: true, labelChange: true }));
      body.append(h(`<div class="legend">${series.map((x) => `<span class="mk"><i class="sw" style="background:${x.color}"></i>${x.label}</span>`).join('')}<span class="mk muted">percentile</span></div>
        <div class="bar-note">${esc(focus.label)}. Each line ends with its change since ${p.years[0]}. Did low performers (10th percentile) and high performers (90th) move together?</div>`));
      if (t.depth === 'expert') body.append(h(`<div class="bar-note">${spreadStats(p, p.years[0])}</div>`));
    } else {
      requestAnimationFrame(() => spreadChart(host, { places: p.places, year: p.latest, colorOf: ctx.color, focus: p.focus }));
      body.append(h(`<div class="bar-note">${p.latest}. Box = middle half of students (25th–75th percentile); whiskers reach the 10th and 90th.</div>`));
      if (t.depth === 'expert') {
        // the numbers behind the boxes, with each average's margin and a spread figure (SD ≈ (P90 − P10) / 2.563 if scores are roughly normal)
        const rows = p.places.map((pl) => ({ pl, v: pl.points.find((pt) => pt.year === p.latest), m: (p.means || {})[pl.key] })).filter((r) => r.v && r.v.p10 != null);
        const cells = (r) => ['p10', 'p25', 'p50', 'p75', 'p90'].map((k) => `<td>${r.v[k] == null ? '‡' : Math.round(r.v[k])}</td>`).join('');
        body.append(h(`<div class="table-wrap"><table class="data fit"><thead><tr><td></td><th scope="col">10th</th><th scope="col">25th</th><th scope="col">Median</th><th scope="col">75th</th><th scope="col">90th</th><th scope="col">Average</th><th scope="col">SD (est.)</th></tr></thead><tbody>
          ${rows.map((r) => `<tr><th scope="row">${esc(r.pl.label)}</th>${cells(r)}<td>${r.m?.value != null ? `${r.m.value.toFixed(1)}${r.m.se ? ` ±${(1.96 * r.m.se).toFixed(1)}` : ''}` : '—'}</td><td>${r.v.p90 != null ? ((r.v.p90 - r.v.p10) / 2.563).toFixed(0) : '—'}</td></tr>`).join('')}
          </tbody></table></div><div class="table-note">SD estimated as (90th − 10th) / 2.563, which assumes roughly normal scores. A difference in averages divided by the SD is the effect size (Cohen's d).</div>`));
      }
    }
    // students vs the average: the chance range of an average is far narrower than the spread of students, and
    // showing only the first makes differences look bigger and surer than they are (Hofman et al. 2020; Zhang et al. 2023)
    const at = (pl) => pl && pl.points.find((pt) => pt.year === p.latest);
    const fp = p.places.find((pl) => pl.key === p.focus) || p.places[0], f = at(fp), fm = (p.means || {})[fp?.key];
    if (f && f.p10 != null && f.p90 != null) {
      const sd = (f.p90 - f.p10) / 2.563;
      const lines = [`In ${esc(fp.label)}, the middle 80% of students score from ${Math.round(f.p10)} to ${Math.round(f.p90)}, a spread of ${Math.round(f.p90 - f.p10)} points.${fm && fm.se ? ` The margin of error of the average is only ±${(1.96 * fm.se).toFixed(1)}.` : ''}`];
      const op = p.places.find((pl) => pl !== fp && at(pl)?.p10 != null && at(pl)?.p90 != null && (p.means || {})[pl.key]?.value != null);
      if (op && fm?.value != null) {
        const o = at(op), osd = (o.p90 - o.p10) / 2.563, ps = Phi((fm.value - p.means[op.key].value) / Math.sqrt(sd * sd + osd * osd));
        lines.push(`Pick one student from each at random: the one from ${esc(fp.label)} scores higher about ${Math.round(ps * 100)}% of the time.`);
      }
      body.append(h(`<p class="${p.outcome ? 'gap-head' : 'bar-note'} outcome-note">${lines.join(' ')}</p>`));
    }
  },

  levels(body, t) {
    const p = t.props;
    if (t.preset === 'cuts' && p.cuts) { cutsView(body, t); return; }
    if (!p.rows.length) { body.append(h('<p class="bar-note">Achievement-level results are not available for this selection.</p>')); return; }
    const focus = t.preset === 'proficient_focus';
    const intro = t.depth === 'intro', expert = t.depth === 'expert';
    const r0 = p.rows[0], tot0 = r0.at_or_above_proficient ?? ((r0.proficient ?? 0) + (r0.advanced ?? 0));
    if (intro) body.append(h(`<p class="gap-head">About <b>${Math.round(tot0 / 10)} in 10</b> students in ${esc(r0.label)} scored at or above Proficient. Proficient is a high bar, not the same as working at grade level.</p>`));
    const segs = [
      ['below', 'Below Basic', focus ? 'var(--grid)' : 'var(--seq-200)', focus ? 'var(--ink-2)' : 'var(--seq-700)'],
      ['basic', 'Basic', focus ? 'var(--axis)' : 'var(--seq-300)', focus ? 'var(--ink-2)' : '#0b0b0b'],
      ['proficient', 'Proficient', 'var(--seq-550)', '#fff'],
      ['advanced', 'Advanced', 'var(--seq-700)', '#fff'],
    ];
    for (const r of p.rows) {
      const stack = segs.map(([k, label, bg, ink]) => `<span style="flex:${Math.max(0.5, r[k])};background:${bg};color:${inkOn(bg, ink)}" data-k="${label}" data-v="${r[k]}">${r[k] >= 7 ? `${Math.round(r[k])}%` : r[k] >= 3 ? Math.round(r[k]) : ''}</span>`).join('');
      const tot = r.at_or_above_proficient ?? ((r.proficient ?? 0) + (r.advanced ?? 0));
      const row = h(`<div class="stack-row"><span class="name">${esc(r.label)}${focus ? `<br><b style="font-size:17px">${Math.round(tot)}%</b> <span class="tile-sub" style="display:inline">at or above Proficient</span>`
        : `<br><span class="tile-sub" style="display:inline">${Math.round(tot)}% at or above Proficient</span>`}</span><div class="stack">${stack}</div></div>`).firstChild;
      row.querySelectorAll('.stack span').forEach((s) => {
        s.addEventListener('pointermove', (e) => showTip(`<b>${esc(r.label)}</b><div class="tt-row"><span>${s.dataset.k}</span><span>${Math.round(+s.dataset.v)}%</span></div>`, e.clientX, e.clientY));
        s.addEventListener('pointerleave', hideTip);
      });
      body.append(row);
    }
    body.append(h(`<div class="legend">${segs.map(([, label, bg]) => `<span class="mk"><i class="sw" style="background:${bg}"></i>${label}</span>`).join('')}</div>
      <div class="bar-note">${p.year}. Percentages may not sum to 100 due to rounding.</div>`));
    if (expert && p.cuts?.pct) {
      // where each cut score falls among students: the share above a cut depends on where the cut sits in the spread
      const c = p.cuts, q = c.pct, ks = [[10, 'p10'], [25, 'p25'], [50, 'p50'], [75, 'p75'], [90, 'p90']];
      const pctOf = (v) => { if (v <= q.p10) return '10th or lower'; if (v >= q.p90) return '90th or higher';
        for (let i = 1; i < ks.length; i++) { const [a, ka] = ks[i - 1], [b, kb] = ks[i];
          if (v <= q[kb]) return `${Math.round(a + (b - a) * (v - q[ka]) / (q[kb] - q[ka]))}th`; } return ''; };
      body.append(h(`<table class="data fit cut-table"><thead><tr><th scope="col">Cut score</th><th scope="col">Score</th><th scope="col">Percentile in ${esc(c.place)}</th><th scope="col">Points from the middle student</th></tr></thead><tbody>
        ${[['Basic', c.basic], ['Proficient', c.proficient]].map(([n, v]) => `<tr><th scope="row">${n}</th><td>${v}</td><td>about the ${pctOf(v)}</td><td>${v - q.p50 >= 0 ? '+' : '−'}${Math.abs(v - q.p50).toFixed(0)}</td></tr>`).join('')}
        </tbody></table>
        <div class="bar-note">Scale 0–500. The middle student scored ${Math.round(q.p50)}${c.mean != null ? `, the average ${c.mean.toFixed(1)}` : ''}. The share above a cut depends on how many students sit near it, so the same score change can move the share at Basic and the share at Proficient by different amounts.</div>`));
    }
  },

  table(body, t) {
    const p = t.props;
    const years = t.preset === 'compact' ? p.years.slice(-3) : p.years;
    const full = t.preset === 'full', expert = t.depth === 'expert';
    const suppressed = p.series.some((s) => years.some((y) => { const pt = s.points.find((q) => q.year === y); return pt && pt.value == null; }));
    const rows = p.series.map((s) => `<tr><th scope="row">${esc(s.label)}</th>${years.map((y) => {
      const pt = s.points.find((q) => q.year === y);
      const star = full && pt && pt.latest_vs && pt.latest_vs !== 'ns' && y !== p.latest ? '*' : '';
      const se = expert && pt?.se != null && pt.value != null ? `<span class="cell-se"> (${pt.se.toFixed(1)})</span>` : '';
      return `<td>${pt ? fmt(pt.value, t.unit, true) : '—'}${star}${se}</td>`;
    }).join('')}</tr>`).join('');
    body.append(h(`<div class="table-wrap"><table class="data"><thead><tr><td></td>${years.map((y) => `<th scope="col">${y}</th>`).join('')}</tr></thead><tbody>${rows}</tbody></table></div>
      <div class="table-note">${esc(t.stat_label)}.${suppressed ? ' ‡ Reporting standards not met.' : ''}${full ? ` * Measurably different from ${p.latest} by NAEP's test.` : ''}${expert ? ' Standard errors in parentheses; the margin of error is about 1.96 times the standard error.' : ''}</div>`));
  },

  who(body, t, ctx) {
    // who was tested: the makeup of each place's tested students, from NAEP's own percentages
    const p = t.props;
    if (t.preset === 'within' && p.within) { withinView(body, t, ctx); return; }
    if (!p.places?.length) { body.append(h('<p class="bar-note">Who was tested isn\'t available for this selection.</p>')); return; }
    const expert = t.depth === 'expert';
    const pct = (v) => (v === null || v === undefined ? '‡' : `${expert ? v.toFixed(1) : Math.round(v)}%`);
    // a fixed 0-100% track, so 18% looks like 18% rather than filling the bar
    const bar = (v) => `<span class="who-bar" title="0 to 100%"><i style="width:${v == null ? 0 : Math.min(100, v)}%"></i></span>`;
    // the race/ethnicity mix sits under each place's name, so on a phone it isn't pushed off the right edge
    const rows = p.places.map((x) => {
      const mix = x.race.filter((r) => r.value >= 5).map((r) => `${esc(r.label)} ${pct(r.value)}`).join(' · ');
      return `<tr><th scope="row">${esc(x.label)}${mix ? `<span class="who-race">${mix}</span>` : ''}</th>
      <td>${bar(x.swd)} ${pct(x.swd)}</td><td>${bar(x.ell)} ${pct(x.ell)}</td></tr>`;
    }).join('');
    body.append(h(`<div class="table-wrap"><table class="data who"><thead><tr><th></th><th>Students with disabilities</th><th>English learners</th></tr></thead><tbody>${rows}</tbody></table></div>
      <div class="bar-note">Share of tested students, ${p.year}; each bar runs from 0 to 100%. Under each name: its tested students by race/ethnicity (groups of 5% or more). Places that test different students can differ for that reason alone. Exclusion and accommodation rates: <a href="${esc(p.inclusion_url)}" target="_blank" rel="noopener">NAEP inclusion</a>.</div>`));
    if (expert && p.places.length >= 2) {
      const [a, b] = p.places, d = (k) => (a[k] != null && b[k] != null ? `${sgn(a[k] - b[k], 1)} points` : 'not available');
      body.append(h(`<div class="bar-note">${esc(a.label)} minus ${esc(b.label)}: students with disabilities ${d('swd')}, English learners ${d('ell')}. These are NAEP's weighted shares of each place's tested students; their standard errors aren't in this data, so treat differences of a point or two with care.</div>`));
    }
  },

  supports(body, t, ctx) {
    const card = (c) => `<div class="card"><h3>${esc(c.title)}</h3><p>${esc(c.text)}</p></div>`;
    if (ctx?.spec?.supports_mode === 'classic') { body.append(h(`<div class="cards">${t.supports.map(card).join('')}</div>`)); return; }
    const lead = t.supports.filter((c) => c.lead), more = t.supports.filter((c) => !c.lead);
    const open = lead.length ? lead : more.splice(0, 1);
    body.append(h(`<div class="cards">${open.map(card).join('')}</div>` +
      (more.length ? `<details class="more-cards"><summary>More things to know (${more.length})</summary><div class="cards">${more.map(card).join('')}</div></details>` : '')));
    body.querySelector('.more-cards')?.addEventListener('toggle', (e) => {
      if (e.target.open) more.forEach((c) => ctx?.log?.('card_open', { card: c.id, tile: 'supports' }));
    });
  },

  methods(body, t) {
    body.append(h(`<ul class="links">${t.props.links.map((l) => `<li><a href="${esc(l.url)}" target="_blank" rel="noopener">${esc(l.title)}</a></li>`).join('')}</ul>`));
    // advanced: the statistics behind every test in this app, in one place
    if (t.depth === 'expert') body.append(h(`<div class="bar-note">How NAEP's tests work: each average comes from plausible values, its standard error from jackknife replicate weights, and a comparison across years adds linking error. Tests are two-sided at the 5% level; comparisons of many places are adjusted for the number of comparisons (the Benjamini–Hochberg procedure).</div>`));
  },

  grow(body, t, ctx) {
    const p = t.props;
    body.append(h(`${p.progress ? `<p class="grow-progress">${esc(p.progress)}</p>` : ''}<p class="grow-goal">${esc(p.goal)}</p>
      <p class="grow-tip">${esc(p.tip)}${p.link ? ` <a href="${esc(p.link.url)}" target="_blank" rel="noopener">${esc(p.link.title)}</a>` : ''}</p>`));
    if (p.try.length) {
      const wrap = document.createElement('div');
      wrap.className = 'fups';
      wrap.append(h('<span class="grow-try">Try asking</span>'));
      for (const q of p.try) {
        const b = h(`<button type="button" class="chip">${esc(q)}</button>`).firstChild;
        b.addEventListener('click', () => ctx.ask(q));
        wrap.append(b);
      }
      body.append(wrap);
    }
    if (p.vis_tip) body.append(h(`<p class="grow-vis"><b>Reading the charts:</b> ${esc(p.vis_tip)}</p>`));
    if (p.vis_try) {
      const b = h(`<button type="button" class="chip">${esc(p.vis_try)}</button>`).firstChild;
      b.addEventListener('click', () => ctx.ask(p.vis_try));
      const wrap = document.createElement('div'); wrap.className = 'fups'; wrap.append(b); body.append(wrap);
    }
  },

  followups(body, t, ctx) {
    if (t.props.explore?.length) {
      // Explore next: optional invitations after the answer (docs/plan.md step 2); nothing is gated
      const KIND = { deepen: 'Open a tool', broaden: 'Transform the tools' };
      const list = document.createElement('div');
      list.className = 'explore';
      for (const it of t.props.explore) {
        const row = document.createElement(it.action === 'link' ? 'a' : 'button');
        row.className = `explore-item explore-item--${it.kind}`;
        if (it.action === 'link') { row.href = it.url; row.target = '_blank'; row.rel = 'noopener'; } else row.type = 'button';
        row.innerHTML = `<span class="explore-k">${KIND[it.kind] || ''}</span><span class="explore-t">${esc(it.text)}</span><span class="explore-why">${esc(it.why || '')}</span>`;
        row.addEventListener('click', () => {
          ctx.log?.('followup_click', { followup: it.kind, check: it.kind === 'deepen' });
          ctx.noteExplored?.(it.kind === 'deepen' ? it.dynamic : it.kind === 'broaden' ? `dim:${it.dim}` : 'explain');
          if (it.action === 'view') ctx.addView?.(it.tile);
          else if (it.action === 'refine') ctx.refine?.(it.change);
          else if (it.action === 'ask') ctx.ask(it.ask);
        });
        list.append(row);
      }
      body.append(list);
      const cov = t.props.coverage || [];
      if (cov.length) {
        const strip = document.createElement('div');
        strip.className = 'coverage';
        strip.append(Object.assign(document.createElement('span'), { className: 'moves-k', textContent: `Explored so far: ${cov.filter((c) => c.seen).length} of ${cov.length}` }));
        for (const c of cov) {
          const b = Object.assign(document.createElement('button'), { type: 'button', className: `chip chip--cov${c.seen ? ' is-seen' : ''}` });
          b.textContent = (c.seen ? '✓ ' : '') + c.label;
          b.disabled = c.seen || !c.tile;
          b.title = c.seen ? 'You have explored this' : c.tile ? 'Open this tool' : 'Not available for this question';
          if (!b.disabled) b.addEventListener('click', () => { ctx.log?.('followup_click', { followup: `move:view:${c.tile}`, check: true }); ctx.noteExplored?.(c.dynamic); ctx.addView?.(c.tile); });
          strip.append(b);
        }
        body.append(strip);
      }
      return;
    }
    const wrap = document.createElement('div');
    wrap.className = 'fups';
    for (const it of t.props.items) {
      const b = h(`<button type="button" class="chip${it.check ? ' chip--check' : ''}">${it.check ? '<span class="check-k">Check</span> ' : ''}${esc(it.text)}</button>`).firstChild;
      b.addEventListener('click', () => { ctx.log?.('followup_click', { followup: it.id, check: !!it.check }); ctx.ask(it.text); });
      wrap.append(b);
    }
    body.append(wrap);
  },
};

// supports render as cards in their own tile; elsewhere as expandable chips
export const SUPPORTS_INLINE = (t) => t.type !== 'supports';

function compareAlt(items, t, p, ctx) {
  const wrap = document.createElement('div');
  const focusItem = items.find((i) => i.key === p.focus);
  const fv = focusItem?.value ?? null;
  const W = 100;
  const z = 1.96, minSpan = t.unit === '%' ? 10 : 20;
  if (t.preset === 'dots') {
    // each result with its margin of error, on a scale wide enough that a few points look like a few points
    const ok = items.filter((i) => i.value !== null);
    let lo = Math.min(...ok.map((i) => i.value - z * (i.se || 0))), hi = Math.max(...ok.map((i) => i.value + z * (i.se || 0)));
    if (hi - lo < minSpan) { const mid = (hi + lo) / 2; lo = mid - minSpan / 2; hi = mid + minSpan / 2; }
    const pos = (v) => ((v - lo) / (hi - lo)) * W;
    wrap.className = 'dots';
    for (const it of items) {
      const color = p.dimension === 'places' ? ctx.color(it.key) : it.key === p.focus ? 'var(--series-1)' : 'var(--seq-500)';
      const ci = it.value !== null && it.se ? `<b class="ci" style="left:${pos(it.value - z * it.se).toFixed(1)}%;width:${(pos(it.value + z * it.se) - pos(it.value - z * it.se)).toFixed(1)}%;background:${color}"></b>` : '';
      const sigTxt = it.sig && it.key !== p.focus ? `, ${SIG_WORD[it.sig]} than ${p.focus_label}` : '';
      const row = h(`<div class="dot-row ${it.key === p.focus ? 'focus' : ''}"><span class="name">${esc(it.label)}</span>
        <div class="dot-track" role="img" aria-label="${esc(`${it.label}: ${fmt(it.value, t.unit, true)}${it.se ? `, margin of error ±${(z * it.se).toFixed(1)}` : ''}${sigTxt}`)}">${ci}${it.value === null ? '' : `<i style="left:${pos(it.value).toFixed(1)}%;background:${color}"></i>`}</div>
        <span class="bar-val">${fmt(it.value, t.unit, true)}</span></div>`).firstChild;
      row.addEventListener('pointermove', (e) => showTip(`<b>${esc(it.label)}</b><div class="tt-row"><span>${p.year}</span><span>${fmt(it.value, t.unit, true)}</span></div>${it.se ? `<div class="tt-row"><span>Margin of error</span><span>±${(z * it.se).toFixed(1)}</span></div>` : ''}${it.sig && it.key !== p.focus ? `<div>${SIG_WORD[it.sig]} than ${esc(p.focus_label)}</div>` : ''}`, e.clientX, e.clientY));
      row.addEventListener('pointerleave', hideTip);
      wrap.append(row);
    }
    wrap.append(h(`<div class="bar-note">${p.year}. Lines show each result's margin of error, on a scale from ${fmt(lo, t.unit)} to ${fmt(hi, t.unit)}. NAEP's test, not whether the lines overlap, decides whether two results differ.</div>`));
  } else {
    // each difference with its own margin of error around zero; differences NAEP doesn't call significant are grey
    wrap.className = 'diffs';
    const fse = focusItem?.se || 0;
    const diffs = items.map((i) => ({ ...i, d: i.value === null || fv === null ? null : i.value - fv, sd: Math.sqrt((i.se || 0) ** 2 + fse ** 2) }));
    const m = Math.max(minSpan / 2, ...diffs.filter((x) => x.d !== null && x.key !== p.focus).map((x) => Math.abs(x.d) + z * x.sd));
    const pos = (v) => 50 + (v / m) * 50;
    for (const it of diffs) {
      if (it.key === p.focus) continue;
      const real = it.sig && it.sig !== 'ns';
      const color = !real ? 'var(--muted-mark)' : it.d >= 0 ? 'var(--div-pos)' : 'var(--div-neg)';
      const bar = it.d === null ? '' : `<i style="left:${Math.min(50, pos(it.d)).toFixed(1)}%;width:${Math.abs(pos(it.d) - 50).toFixed(1)}%;background:${color}"></i>`;
      const ci = it.d === null || !it.sd ? '' : `<b class="ci" style="left:${pos(it.d - z * it.sd).toFixed(1)}%;width:${(pos(it.d + z * it.sd) - pos(it.d - z * it.sd)).toFixed(1)}%"></b>`;
      const sig = it.sig === 'ns' ? ' <span class="sig-tag">not measurable</span>' : it.sig ? ' <span class="sig-tag hi">measurable</span>' : '';
      const said = it.d === null ? 'no result' : `${sgn(it.d, 1)}${it.sd ? `, margin of error ±${(z * it.sd).toFixed(1)}` : ''}${it.sig === 'ns' ? ', not measurable' : it.sig ? ', measurable' : ''}`;
      const row = h(`<div class="diff-row"><span class="name">${esc(it.label)}</span>
        <div class="diff-track" role="img" aria-label="${esc(`${it.label}: ${said}`)}"><span class="zero"></span>${bar}${ci}</div>
        <span class="bar-val">${it.d === null ? '‡' : sgn(it.d, 1)}${sig}</span></div>`).firstChild;
      wrap.append(row);
    }
    wrap.append(h(`<div class="bar-note">Difference from ${esc(p.focus_label)} (${fmt(fv, t.unit, true)}), ${p.year}, with each difference's margin of error. Grey: not measurably different, by NAEP's test. The scale runs ±${m.toFixed(0)}.</div>`));
  }
  return wrap;
}

// CSV for any tile with data
// the numbers behind a tool, as rows (first row = headers), or null for tools without data
export function tileRows(t) {
  const p = t.props || {};
  const vr = versionRows(t);
  if (vr) return vr;
  const rows = [];
  if (p.pool && p.items) {
    rows.push(['name', 'year', 'estimate', 'standard error', 'set']);
    for (const it of p.items) rows.push([it.label, p.latest, it.est, it.se, 'selected']);
    for (const it of p.pool) rows.push([it.label, p.latest, it.est, it.se, p.pool_kind]);
  } else if (p.items && p.large_city !== undefined) {
    rows.push(['district', 'year', 'value', 'standard error', p.ref_year ? `value ${p.ref_year}` : '']);
    for (const it of p.items) rows.push([it.label, p.year, it.value, it.se, it.ref_value ?? '']);
  } else if (p.series) {
    rows.push(['series', 'year', 'value', `vs ${p.latest}`]);
    rows[0].splice(3, 0, 'standard error');
    for (const s of p.series) for (const pt of s.points) rows.push([s.label, pt.year, pt.value, pt.se ?? '', pt.latest_vs || '']);
  } else if (p.items) {
    rows.push(['name', 'year', 'value', `vs ${p.focus_label}`]);
    for (const it of p.items) rows.push([it.label, p.year, it.value, it.sig || '']);
  } else if (p.states) {
    rows.push(['state', 'year', 'value', p.ref_year ? `value ${p.ref_year}` : '']);
    for (const s of p.states) rows.push([s.label, p.year, s.value, s.ref_value ?? '']);
  } else if (p.points && p.a) {
    rows.push(['year', p.a.label, p.b.label, 'gap', `gap vs ${p.latest}`]);
    for (const pt of p.points) rows.push([pt.year, pt.a, pt.b, pt.gap, pt.latest_vs || '']);
  } else if (p.places && p.percentiles) {
    rows.push(['place', 'year', ...p.percentiles]);
    for (const pl of p.places) for (const pt of pl.points) rows.push([pl.label, pt.year, ...p.percentiles.map((k) => pt[k])]);
  } else if (p.rows) {
    rows.push(['place', 'below basic', 'basic', 'proficient', 'advanced']);
    for (const r of p.rows) rows.push([r.label, r.below, r.basic, r.proficient, r.advanced]);
  } else return null;
  return rows;
}
export function tileCsv(t) {
  const rows = tileRows(t);
  if (!rows) return null;
  return rows.map((r) => r.map((c) => (c === null || c === undefined ? '' : typeof c === 'number' ? +c.toFixed(3) : `"${String(c).replace(/"/g, '""')}"`)).join(',')).join('\n');
}
