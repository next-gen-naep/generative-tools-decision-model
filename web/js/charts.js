// Small SVG chart helpers. No dependencies.
const NS = 'http://www.w3.org/2000/svg';
const tip = () => document.getElementById('tooltip');

export const SERIES = ['var(--series-1)', 'var(--series-2)', 'var(--series-3)', 'var(--series-4)'];

export function el(tag, attrs = {}, parent) {
  const n = document.createElementNS(NS, tag);
  for (const [k, v] of Object.entries(attrs)) if (v !== undefined && v !== null) n.setAttribute(k, v);
  if (parent) parent.appendChild(n);
  return n;
}

// a signed number with a true minus sign: +2.4, −0.2, 0.0
export function sgn(v, dp = 1) { const r = Number(v.toFixed(dp)); return `${r > 0 ? '+' : r < 0 ? '−' : ''}${Math.abs(r).toFixed(dp)}`; }
export function fmt(v, unit, precise = false) {
  if (v === null || v === undefined) return '‡';
  return unit === '%' ? `${Math.round(v)}%` : precise ? v.toFixed(1) : String(Math.round(v));
}

export function showTip(html, x, y) {
  const t = tip();
  t.innerHTML = html;
  t.hidden = false;
  const r = t.getBoundingClientRect();
  let left = x + 14, top = y + 14;
  if (left + r.width > innerWidth - 8) left = x - r.width - 14;
  if (top + r.height > innerHeight - 8) top = y - r.height - 14;
  t.style.left = `${Math.max(8, left)}px`;
  t.style.top = `${Math.max(8, top)}px`;
}
export const hideTip = () => { tip().hidden = true; };

function niceDomain(vals, unit) {
  let lo = Math.min(...vals), hi = Math.max(...vals);
  const pad = Math.max((hi - lo) * 0.15, unit === '%' ? 3 : 2);
  lo -= pad; hi += pad;
  if (unit === '%') { lo = Math.max(0, lo); hi = Math.min(100, hi); }
  const span = hi - lo;
  const step = span > 160 ? 50 : span > 70 ? 25 : span > 30 ? 10 : span > 12 ? 5 : 2;
  return [Math.floor(lo / step) * step, Math.ceil(hi / step) * step, step];
}

/**
 * Line chart.
 * opts: { series:[{key,label,color,points:[{year,value,latest_vs}]}], unit, focus,
 *         mode:'glance'|'explore'|'rigorous'|'compare', significance:bool, covid:bool,
 *         latest, hidden:Set }
 */
// label placement: an estimated box for a line of 12px chart text, and how badly it collides
function textBox(x, y, anchor, text, strong = false) {
  const w = String(text).length * (strong ? 7 : 6.4) + 4;
  const x0 = anchor === 'end' ? x - w : anchor === 'middle' ? x - w / 2 : x;
  return { x0, x1: x0 + w, y0: y - 12, y1: y + 3 };
}
const overlap = (a, b) => a.x0 < b.x1 && b.x0 < a.x1 && a.y0 < b.y1 && b.y0 < a.y1;
function hits(b, lines) {   // how many short pieces of the drawn lines (and their markers) fall inside the box
  let n = 0;
  for (const pts of lines) {
    for (const [px, py] of pts) if (px > b.x0 - 5 && px < b.x1 + 5 && py > b.y0 - 5 && py < b.y1 + 5) n += 3;
    for (let i = 1; i < pts.length; i++) {
      const [ax, ay] = pts[i - 1], [bx, by] = pts[i], k = Math.max(2, Math.ceil(Math.hypot(bx - ax, by - ay) / 3));
      for (let j = 1; j < k; j++) { const px = ax + (bx - ax) * j / k, py = ay + (by - ay) * j / k; if (px > b.x0 && px < b.x1 && py > b.y0 - 2 && py < b.y1 + 2) n++; }
    }
  }
  return n;
}

export function lineChart(host, opts) {
  host.innerHTML = '';
  const W = Math.max(260, host.clientWidth), H = Math.max(140, host.clientHeight || 240);
  const glance = opts.mode === 'glance';
  const visible = opts.series.filter((s) => !opts.hidden?.has(s.key));
  const pts = visible.flatMap((s) => s.points.filter((p) => p.value !== null));
  if (!pts.length) { host.textContent = 'No reportable values.'; return; }
  // the chance band: where each estimate could plausibly be given sampling (±1.96 standard errors), for the focus
  // series (or the only one); shown as a shaded range rather than error bars (Correll & Gleicher 2014)
  const bandSeries = opts.band ? (visible.find((s) => s.key === opts.focus) || (visible.length === 1 ? visible[0] : null)) : null;
  const bandPts = bandSeries ? bandSeries.points.filter((p) => p.value !== null && p.se) : [];
  const base = opts.baseline;  // band around the base year: values inside it would not be a measurable change from then
  const domainVals = pts.map((p) => p.value).concat(bandPts.flatMap((p) => [p.value - 1.96 * p.se, p.value + 1.96 * p.se]))
    .concat(base ? [base.value - base.margin, base.value + base.margin] : [])
    .concat((opts.hopsRange || []));
  const direct = (opts.direct ?? visible.length <= 4) && W > 380;
  // too narrow for names: a single line still ends with its value, in a slim margin
  const valueOnly = !direct && visible.length === 1 && !opts.labelChange;
  const M = { t: 14, r: direct ? 118 : valueOnly ? 40 : 14, b: glance ? 22 : 26, l: glance && !opts.zero ? 8 : 38 };  // from zero, even the quick look needs its axis numbers
  const years = [...new Set(opts.series.flatMap((s) => s.points.map((p) => p.year)))].sort((a, b) => a - b);
  // opts.zero: the axis starts at zero, so a change is seen against the whole scale (axis controls)
  let [lo, hi, step] = niceDomain(opts.zero ? domainVals.concat([0]) : domainVals, opts.unit);
  if (opts.zero) lo = 0;
  const x = (y) => M.l + (years.length === 1 ? 0.5 : (y - years[0]) / (years.at(-1) - years[0])) * (W - M.l - M.r);
  const yS = (v) => M.t + (1 - (v - lo) / (hi - lo)) * (H - M.t - M.b);
  const svg = el('svg', { viewBox: `0 0 ${W} ${H}`, role: 'img', 'aria-label': opts.aria || 'Line chart' }, host);

  const taken = [];   // boxes of labels already placed, so later labels keep clear of them
  const rules = [];   // horizontal lines a label shouldn't sit on: [x0, x1, y, weight] (gridlines weigh little, dashed lines more)
  if (opts.covid && years.includes(2019) && years.includes(2022)) {
    // hatched, so the COVID period doesn't look like the grey "no measurable change" box
    const defs = el('defs', {}, svg), pat = el('pattern', { id: `covid-${Math.random().toString(36).slice(2, 8)}`, width: 6, height: 6, patternUnits: 'userSpaceOnUse', patternTransform: 'rotate(45)' }, defs);
    el('line', { x1: 0, x2: 0, y1: 0, y2: 6, stroke: 'var(--axis)', 'stroke-width': 1.5, opacity: 0.5 }, pat);
    el('rect', { x: x(2019), y: M.t, width: x(2022) - x(2019), height: H - M.t - M.b, fill: `url(#${pat.id})` }, svg);
    const t = el('text', { x: (x(2019) + x(2022)) / 2, y: M.t + 11, 'text-anchor': 'middle' }, svg);
    t.textContent = 'COVID-19 disruption';
    taken.push(textBox((x(2019) + x(2022)) / 2, M.t + 11, 'middle', t.textContent));
  }
  if (!glance || opts.zero) {
    for (let v = lo; v <= hi + 1e-9; v += glance ? Math.max(step, (hi - lo) / 2) : step) {
      el('line', { x1: M.l, x2: W - M.r, y1: yS(v), y2: yS(v), stroke: 'var(--grid)', 'stroke-width': 1 }, svg);
      rules.push([M.l, W - M.r, yS(v), 2]);
      const t = el('text', { x: M.l - 6, y: yS(v) + 4, 'text-anchor': 'end' }, svg);
      t.textContent = opts.unit === '%' ? `${v}%` : v;
    }
  }
  el('line', { x1: M.l, x2: W - M.r, y1: H - M.b, y2: H - M.b, stroke: 'var(--axis)' }, svg);
  if (bandPts.length >= 2) {
    const up = bandPts.map((p) => `${x(p.year)},${yS(p.value + 1.96 * p.se)}`);
    const dn = bandPts.slice().reverse().map((p) => `${x(p.year)},${yS(p.value - 1.96 * p.se)}`);
    el('polygon', { points: up.concat(dn).join(' '), fill: bandSeries.color, 'fill-opacity': 0.14, stroke: 'none' }, svg);
    const tb = el('text', { x: x(bandPts.at(-1).year) - 4, y: yS(bandPts.at(-1).value - 1.96 * bandPts.at(-1).se) + 12, 'text-anchor': 'end', 'font-size': 12, class: 'halo' }, svg);
    tb.textContent = 'margin of error';
  }
  let bandLabel = null;
  if (base && years.includes(base.from)) {
    const x0 = x(base.from), x1 = x(Math.max(...years.filter((y) => y >= base.from)));
    const y0 = yS(base.value + base.margin), y1 = yS(base.value - base.margin);
    el('rect', { x: x0, y: y0, width: Math.max(1, x1 - x0), height: Math.max(1, y1 - y0), fill: 'var(--ink)', 'fill-opacity': 0.06 }, svg);
    for (const yy of [y0, y1]) { el('line', { x1: x0, x2: x1, y1: yy, y2: yy, stroke: 'var(--ink-2)', 'stroke-width': 1, 'stroke-dasharray': '3 3' }, svg); rules.push([x0, x1, yy, 6]); }
    // its label is placed after the lines, where it crosses none of them
    bandLabel = { x0, x1, y0, y1, text: `no measurable change from ${base.from}` };
  }
  const tickYears = glance ? [years[0], years.at(-1)] : years.filter((y, i) => years.length <= 7 || i % 2 === 0 || i === years.length - 1);
  for (const yr of tickYears) {
    const t = el('text', { x: x(yr), y: H - M.b + 16, 'text-anchor': 'middle' }, svg);
    t.textContent = yr;
  }

  const showSig = opts.mode === 'rigorous' || opts.significance;
  const labels = [], lines = [];
  visible.forEach((s) => {
    const color = s.color;
    const isFocus = s.key === opts.focus;
    const segs = [];
    let cur = [];
    for (const p of s.points) {
      if (p.value === null) { if (cur.length) segs.push(cur); cur = []; } else cur.push(p);
    }
    if (cur.length) segs.push(cur);
    for (const seg of segs) {
      lines.push(seg.map((p) => [x(p.year), yS(p.value)]));
      el('path', {
        d: seg.map((p, i) => `${i ? 'L' : 'M'}${x(p.year).toFixed(1)},${yS(p.value).toFixed(1)}`).join(''),
        fill: 'none', stroke: color, 'stroke-width': glance && isFocus ? 2.5 : 2,
        'stroke-linejoin': 'round', 'stroke-linecap': 'round',
        'stroke-dasharray': s.national ? '5 4' : null,
      }, svg);
    }
    if (!glance) {
      for (const p of s.points) {
        if (p.value === null) continue;
        const isLatest = p.year === opts.latest;
        let fill = color, stroke = 'var(--surface)', r = 3.5;
        if (showSig && !isLatest) {
          if (p.latest_vs === 'ns') { fill = 'var(--surface)'; stroke = color; r = 4; }
          else if (p.latest_vs === 'higher' || p.latest_vs === 'lower') { r = 4.5; }
        }
        if (showSig && isLatest) r = 4.5;
        el('circle', { cx: x(p.year), cy: yS(p.value), r, fill, stroke, 'stroke-width': 2 }, svg);
        // the year every other dot is tested against gets a ring, so it doesn't read as "different from itself"
        if (showSig && isLatest) el('circle', { cx: x(p.year), cy: yS(p.value), r: 8, fill: 'none', stroke: color, 'stroke-width': 1.5 }, svg);
      }
    }
    // opts.values: each value written on its mark (readers who ask for a value)
    if (opts.values && isFocus) {
      for (const p of s.points) {
        if (p.value === null) continue;
        const t = el('text', { x: x(p.year), y: yS(p.value) - 9, 'text-anchor': 'middle', class: 'lbl-ink val-lbl' }, svg);
        t.textContent = fmt(p.value, opts.unit);
      }
    }
    const last = [...s.points].reverse().find((p) => p.value !== null);
    if (last) labels.push({ s, y: yS(last.value), x: x(last.year), v: last.value });
  });

  // direct labels, nudged apart (on a narrow chart a single line keeps just its value)
  if (direct || glance || valueOnly) {
    labels.sort((a, b) => a.y - b.y);
    for (let i = 1; i < labels.length; i++) if (labels[i].y - labels[i - 1].y < 14) labels[i].y = labels[i - 1].y + 14;
    for (const l of labels) {
      const t = el('text', { x: l.x + 8, y: l.y + 4, class: `${l.s.key === opts.focus ? 'lbl-strong' : 'lbl-ink'} halo` }, svg);
      if (opts.labelChange) {   // "25th −6.2": the series and how much it moved since the first year
        const first = l.s.points.find((p) => p.value !== null), d = l.v - first.value;
        t.textContent = `${truncate(l.s.label, 13)} ${d >= 0 ? '+' : '−'}${fmt(Math.abs(d), opts.unit)}`;
      } else if (valueOnly || (!direct && visible.length === 1)) t.textContent = fmt(l.v, opts.unit);
      else t.textContent = `${fmt(l.v, opts.unit)} ${truncate(l.s.label, direct ? 13 : 18)}`;
      taken.push(textBox(l.x + 8, l.y + 4, 'start', t.textContent, true));
    }
  }

  // opts.diff: the change itself, drawn and labeled (readers who compare): a dashed line at the first year's value
  // and a bracket from it to the latest value; the label takes the first spot that crosses no line or label
  const inPlot = (b) => b.x0 >= 0 && b.x1 <= W && b.y0 >= M.t - 2 && b.y1 <= H - M.b + 2;
  const place = (cands, text, strong) => {
    const scored = cands.map((c, i) => { const b = textBox(c.x, c.y, c.anchor, text, strong);
      const ruled = rules.reduce((n, [a, z, ry, wt]) => n + (ry > b.y0 + 1 && ry < b.y1 - 1 && a < b.x1 && z > b.x0 ? wt : 0), 0);
      return { c, b, bad: (inPlot(b) ? 0 : 50) + hits(b, lines) + ruled + 5 * taken.filter((o) => overlap(b, o)).length + i * 0.01 }; });
    const best = scored.sort((a, b) => a.bad - b.bad)[0];
    taken.push(best.b);
    return best.c;
  };
  if (opts.diff) {
    const { y0, v0, y1, v1 } = opts.diff, xa = x(y0), xb = x(y1), ya = yS(v0), yb = yS(v1);
    el('line', { x1: xa, x2: xb, y1: ya, y2: ya, stroke: 'var(--ink-2)', 'stroke-width': 1, 'stroke-dasharray': '3 3' }, svg);
    rules.push([xa, xb, ya, 6]);
    el('line', { x1: xb - 6, x2: xb - 6, y1: ya, y2: yb, stroke: 'var(--ink)', 'stroke-width': 1.5 }, svg);
    const d = v1 - v0, text = `${d >= 0 ? '+' : '−'}${fmt(Math.abs(d), opts.unit)} since ${y0}`;
    const top = Math.min(ya, yb), bot = Math.max(ya, yb), mid = (ya + yb) / 2 + 4;
    const c = place([
      { x: xb - 10, y: mid, anchor: 'end' }, { x: xb - 10, y: top - 7, anchor: 'end' }, { x: xb - 10, y: bot + 15, anchor: 'end' },
      { x: xa + 10, y: top - 7, anchor: 'start' }, { x: xa + 10, y: bot + 15, anchor: 'start' },
      { x: (xa + xb) / 2, y: top - 7, anchor: 'middle' }, { x: (xa + xb) / 2, y: bot + 15, anchor: 'middle' },
    ], text, true);
    const t = el('text', { x: c.x, y: c.y, 'text-anchor': c.anchor, class: 'lbl-strong diff-lbl halo' }, svg);
    t.textContent = text;
  }
  if (bandLabel) {
    const { x0, x1, y0, y1, text } = bandLabel;
    const c = place([
      { x: x0 + 4, y: y0 - 4, anchor: 'start' }, { x: x0 + 4, y: y1 + 13, anchor: 'start' },
      { x: (x0 + x1) / 2, y: y0 - 4, anchor: 'middle' }, { x: (x0 + x1) / 2, y: y1 + 13, anchor: 'middle' },
      { x: x1 - 4, y: y0 - 4, anchor: 'end' }, { x: x1 - 4, y: y1 + 13, anchor: 'end' },
      ...(y1 - y0 > 16 ? [{ x: x0 + 4, y: (y0 + y1) / 2 + 4, anchor: 'start' }, { x: (x0 + x1) / 2, y: (y0 + y1) / 2 + 4, anchor: 'middle' }] : []),
    ], text, false);
    const t = el('text', { x: c.x, y: c.y, 'text-anchor': c.anchor, 'font-size': 12, fill: 'var(--ink-2)', class: 'halo' }, svg);
    t.textContent = text;
  }

  host._chart = { svg, x, yS, top: M.t, bottom: H - M.b };  // for overlays such as plausible lines
  if (glance) return;
  // crosshair + tooltip
  const cross = el('line', { y1: M.t, y2: H - M.b, stroke: 'var(--axis)', 'stroke-width': 1, visibility: 'hidden' }, svg);
  const hit = el('rect', { x: M.l, y: M.t, width: W - M.l - M.r, height: H - M.t - M.b, fill: 'transparent' }, svg);
  hit.addEventListener('pointermove', (e) => {
    const bb = svg.getBoundingClientRect();
    const px = (e.clientX - bb.left) * (W / bb.width);
    const yr = years.reduce((a, b) => (Math.abs(x(b) - px) < Math.abs(x(a) - px) ? b : a));
    cross.setAttribute('x1', x(yr)); cross.setAttribute('x2', x(yr)); cross.setAttribute('visibility', 'visible');
    const rows = visible.map((s) => {
      const p = s.points.find((q) => q.year === yr);
      const sig = showSig && p && yr !== opts.latest && p.latest_vs
        ? ` <span style="opacity:.7;font-weight:400">${p.latest_vs === 'ns' ? '≈' : p.latest_vs === 'higher' ? '↑' : '↓'} ${opts.latest}</span>` : '';
      return `<div class="tt-row"><span><i class="sw" style="background:${s.color}"></i>${s.label}</span><span>${p ? fmt(p.value, opts.unit, true) : '—'}${sig}</span></div>`;
    }).join('');
    showTip(`<b>${yr}</b>${rows}`, e.clientX, e.clientY);
  });
  hit.addEventListener('pointerleave', () => { cross.setAttribute('visibility', 'hidden'); hideTip(); });
}

function truncate(s, n) { return s.length > n ? `${s.slice(0, n - 1)}…` : s; }

// ------------------------------------------------------------------ state tile map
export const TILE_GRID = {
  AK: [0, 0], ME: [0, 11], VT: [1, 10], NH: [1, 11],
  WA: [2, 1], ID: [2, 2], MT: [2, 3], ND: [2, 4], MN: [2, 5], IL: [2, 6], WI: [2, 7], MI: [2, 8], NY: [2, 9], RI: [2, 10], MA: [2, 11],
  OR: [3, 1], NV: [3, 2], WY: [3, 3], SD: [3, 4], IA: [3, 5], IN: [3, 6], OH: [3, 7], PA: [3, 8], NJ: [3, 9], CT: [3, 10],
  CA: [4, 1], UT: [4, 2], CO: [4, 3], NE: [4, 4], MO: [4, 5], KY: [4, 6], WV: [4, 7], VA: [4, 8], MD: [4, 9], DE: [4, 10],
  AZ: [5, 2], NM: [5, 3], KS: [5, 4], AR: [5, 5], TN: [5, 6], NC: [5, 7], SC: [5, 8], DC: [5, 9],
  OK: [6, 4], LA: [6, 5], MS: [6, 6], AL: [6, 7], GA: [6, 8],
  HI: [7, 0], TX: [7, 4], FL: [7, 9],
};
const SEQ = ['--seq-100', '--seq-200', '--seq-300', '--seq-400', '--seq-500', '--seq-600', '--seq-700'];

const DIV = ['--div-neg', '--div-neg-2', '--div-mid', '--div-pos-2', '--div-pos'];
const SIG_WORD = { higher: 'measurably higher than', lower: 'measurably lower than', ns: 'not measurably different from' };

// near-black or white text, whichever has more contrast on this background (the shades swap lightness in dark mode)
export function inkOn(bg, fallback) {
  const m = /var\((--[\w-]+)\)/.exec(bg);
  const hex = (m ? getComputedStyle(document.documentElement).getPropertyValue(m[1]) : bg).trim();
  const rgb = /^#([0-9a-f]{6})$/i.exec(hex);
  if (!rgb) return fallback;
  const [r, g, b] = [0, 2, 4].map((i) => parseInt(rgb[1].slice(i, i + 2), 16) / 255).map((v) => (v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4));
  const L = 0.2126 * r + 0.7152 * g + 0.0722 * b;
  return (L + 0.05) / 0.0534 >= 1.05 / (L + 0.05) ? '#0b0b0b' : '#ffffff';   // 0.0534 = near-black's luminance + 0.05
}

export function stateMap(host, { states, national, unit, mode, highlight, ref_year, onPick, focus_state, focus_label }) {
  host.innerHTML = '';
  const grid = document.createElement('div');
  grid.className = 'map-grid';
  grid.setAttribute('role', 'group');
  grid.setAttribute('aria-label', 'Map of states. Use the arrow keys to move between states.');
  const vals = states.filter((s) => s.value !== null).map((s) => s.value);
  const lo = Math.min(...vals), hi = Math.max(...vals);
  const maxDev = Math.max(...vals.map((v) => Math.abs(v - (national ?? v)))) || 1;
  const changes = states.filter((s) => s.value !== null && s.ref_value != null).map((s) => s.value - s.ref_value);
  const maxChg = Math.max(...changes.map(Math.abs), 1);
  const byCode = Object.fromEntries(states.map((s) => [s.code, s]));
  const ranked = [...states].filter((s) => s.value !== null).sort((a, b) => b.value - a.value).map((s) => s.code);
  for (const [code, [r, c]] of Object.entries(TILE_GRID)) {
    const s = byCode[code];
    const cell = document.createElement('button');
    cell.className = 'map-cell' + (highlight?.includes(code) ? ' hl' : '');
    cell.style.gridRow = r + 1; cell.style.gridColumn = c + 1;
    cell.textContent = code;
    let bg = 'var(--surface-2)', ink = 'var(--muted)';
    const tested = s?.shade?.[mode];   // NAEP's own verdict for this view (server/mapshade.py)
    if (s && code === focus_state && mode === 'vs_state') {
      bg = 'var(--surface)'; ink = 'var(--ink)'; cell.classList.add('hl');
    } else if (tested) {
      bg = `var(${DIV[tested.i]})`; ink = tested.i === 2 ? 'var(--ink-2)' : '#fff';
    } else if (s && s.value !== null && mode !== 'vs_state') {
      if (mode === 'change' && s.ref_value != null) {
        const d = (s.value - s.ref_value) / maxChg;
        const steps = ['--div-neg', '--div-neg-2', '--div-mid', '--div-pos-2', '--div-pos'];
        const i = Math.max(0, Math.min(4, Math.round(d * 2) + 2));
        bg = `var(${steps[i]})`; ink = i === 2 ? 'var(--ink-2)' : '#fff';
      } else if (mode === 'vs_national' && national !== null) {
        const d = (s.value - national) / maxDev;
        const steps = ['--div-neg', '--div-neg-2', '--div-mid', '--div-pos-2', '--div-pos'];
        const i = Math.max(0, Math.min(4, Math.round(d * 2) + 2));
        bg = `var(${steps[i]})`; ink = i === 2 ? 'var(--ink-2)' : '#fff';
      } else {
        const i = Math.max(0, Math.min(6, Math.floor(((s.value - lo) / (hi - lo || 1)) * 6.999)));
        bg = `var(${SEQ[i]})`; ink = i >= 3 ? '#fff' : 'var(--seq-700)';
      }
    }
    cell.style.background = bg; cell.style.color = inkOn(bg, ink);
    if (tested?.sig && tested.sig !== 'ns') {
      cell.classList.add(tested.sig === 'higher' ? 'sig-up' : 'sig-down');   // a mark as well as a colour (WCAG 1.4.1)
    }
    if (s) {
      const rank = ranked.indexOf(code) + 1;
      const verdict = tested ? (mode === 'change' ? (tested.sig === 'ns' ? `no measurable change since ${ref_year}` : `measurably ${tested.sig === 'higher' ? 'up' : 'down'} since ${ref_year}`)
        : `${SIG_WORD[tested.sig]} ${mode === 'vs_state' ? focus_label : 'the nation'}`) : '';
      cell.setAttribute('aria-label', `${s.label}, ${s.value === null ? 'no result' : fmt(s.value, unit, true)}${rank ? `, rank ${rank} of ${ranked.length}` : ''}${verdict ? `, ${verdict}` : ''}${onPick ? '. Press Enter to add it to the comparison' : ''}`);
    } else cell.setAttribute('aria-hidden', 'true');
    cell.addEventListener('pointermove', (e) => {
      if (!s) return;
      const rank = ranked.indexOf(code) + 1;
      const diff = s.value !== null && national !== null ? s.value - national : null;
      const chg = s.ref_value != null && s.value !== null ? s.value - s.ref_value : null;
      showTip(`<b>${s.label}</b><div class="tt-row"><span>Result</span><span>${fmt(s.value, unit, true)}${s.se ? ` ± ${(1.96 * s.se).toFixed(1)}` : ''}</span></div>` +
        (chg !== null ? `<div class="tt-row"><span>Change since ${ref_year}</span><span>${sgn(chg, 1)}</span></div>` : '') +
        (rank ? `<div class="tt-row"><span>Rank</span><span>${rank} of ${ranked.length}</span></div>` : '') +
        (diff !== null ? `<div class="tt-row"><span>vs national</span><span>${sgn(diff, 1)}</span></div>` : '') +
        (tested ? `<div class="tt-note">NAEP: ${mode === 'change' ? `the change since ${ref_year} is ${tested.sig === 'ns' ? 'not measurable' : `measurable (${tested.sig === 'higher' ? 'up' : 'down'})`}`
          : `${SIG_WORD[tested.sig]} ${mode === 'vs_state' ? focus_label : 'the nation'}`}${tested.src === 'approx' ? ' (estimated from margins of error)' : ''}</div>` : ''),
      e.clientX, e.clientY);
    });
    cell.addEventListener('pointerleave', hideTip);
    if (onPick && s) {
      cell.style.cursor = 'pointer';
      cell.title = `Add ${s.label} to the comparison`;
      cell.addEventListener('click', () => { hideTip(); onPick(code); });
    }
    cell.tabIndex = -1;
    cell.dataset.r = r; cell.dataset.c = c;
    grid.appendChild(cell);
  }
  // one Tab stop for the whole map; arrow keys move to the nearest state in that direction
  const cells = [...grid.querySelectorAll('.map-cell:not([aria-hidden])')];
  const start = cells.find((x) => x.classList.contains('hl')) || cells[0];
  if (start) start.tabIndex = 0;
  grid.addEventListener('keydown', (e) => {
    const dir = { ArrowRight: [0, 1], ArrowLeft: [0, -1], ArrowDown: [1, 0], ArrowUp: [-1, 0] }[e.key];
    if (!dir || !e.target.classList.contains('map-cell')) return;
    e.preventDefault();
    const r0 = +e.target.dataset.r, c0 = +e.target.dataset.c;
    let best = null, bd = Infinity;
    for (const x of cells) {
      const dr = +x.dataset.r - r0, dc = +x.dataset.c - c0;
      if ((dir[0] && Math.sign(dr) !== dir[0]) || (dir[1] && Math.sign(dc) !== dir[1])) continue;
      const d = dir[0] ? Math.abs(dr) * 10 + Math.abs(dc) : Math.abs(dc) * 10 + Math.abs(dr);
      if (d < bd) { bd = d; best = x; }
    }
    if (best) { e.target.tabIndex = -1; best.tabIndex = 0; best.focus(); }
  });
  host.appendChild(grid);
  const leg = document.createElement('div');
  leg.className = 'map-legend';
  const anyTested = states.some((s) => s.shade?.[mode]);
  // each swatch stays with its words when the legend wraps on a phone
  const sw = (v, label) => `<span class="lg-item"><span class="sw" style="background:var(${v})"></span><span>${label}</span></span>`;
  if (anyTested && mode === 'vs_state') {
    leg.innerHTML = `${sw('--div-neg', '▼ Lower than')}${sw('--div-mid', 'Not measurably different from')}${sw('--div-pos', '▲ Higher than')}<span>${focus_label}</span><span style="margin-left:auto">NAEP's test</span>`;
  } else if (anyTested && mode === 'change') {
    leg.innerHTML = `${sw('--div-neg', '▼ Fell')}${sw('--div-mid', 'No measurable change')}${sw('--div-pos', `▲ Rose since ${ref_year}`)}<span style="margin-left:auto">NAEP's test · darker = larger</span>`;
  } else if (anyTested) {
    leg.innerHTML = `${sw('--div-neg', '▼ Below')}${sw('--div-mid', 'Not measurably different')}${sw('--div-pos', '▲ Above the nation')}<span style="margin-left:auto">NAEP's test · darker = farther</span>`;
  } else if (mode === 'change') {
    leg.innerHTML = `<span>Fell</span><span class="ramp" style="background:linear-gradient(90deg,var(--div-neg),var(--div-mid),var(--div-pos))"></span><span>Rose since ${ref_year}</span><span style="margin-left:auto">±${maxChg.toFixed(0)}</span>`;
  } else if (mode === 'vs_national') {
    leg.innerHTML = `<span>Below national</span><span class="ramp" style="background:linear-gradient(90deg,var(--div-neg),var(--div-mid),var(--div-pos))"></span><span>Above</span><span style="margin-left:auto">National: ${fmt(national, unit, true)}</span>`;
  } else {
    leg.innerHTML = `<span>${fmt(lo, unit)}</span><span class="ramp" style="background:linear-gradient(90deg,var(--seq-100),var(--seq-400),var(--seq-700))"></span><span>${fmt(hi, unit)}</span>`;
  }
  host.appendChild(leg);
}


// ------------------------------------------------------------------ slope chart (start vs end)
export function slopeChart(host, { series, unit, from, to, focus }) {
  host.innerHTML = '';
  const W = Math.max(260, host.clientWidth), H = Math.max(140, host.clientHeight || 240);
  // narrow tiles: margins shrink with the width and names get shorter, so the slopes keep room to be seen
  const narrow = W < 420, side = Math.min(150, Math.round(W * 0.3));
  const M = { t: 22, r: Math.min(side, 90), b: 18, l: side };
  const rows = series.map((s) => ({ s, a: s.points.find((p) => p.year === from)?.value ?? null, b: s.points.find((p) => p.year === to)?.value ?? null }))
    .filter((r) => r.a !== null && r.b !== null);
  if (!rows.length) { host.textContent = 'No reportable values for both years.'; return; }
  const all = rows.flatMap((r) => [r.a, r.b]);
  let lo = Math.min(...all), hi = Math.max(...all); const pad = Math.max(1, (hi - lo) * 0.08); lo -= pad; hi += pad;
  const y = (v) => M.t + (1 - (v - lo) / (hi - lo)) * (H - M.t - M.b);
  const x0 = M.l, x1 = W - M.r;
  const svg = el('svg', { viewBox: `0 0 ${W} ${H}`, role: 'img', 'aria-label': `Change from ${from} to ${to}` }, host);
  for (const [x, yr] of [[x0, from], [x1, to]]) {
    el('line', { x1: x, x2: x, y1: M.t - 6, y2: H - M.b, stroke: 'var(--axis)' }, svg);
    const t = el('text', { x, y: M.t - 10, 'text-anchor': 'middle', class: 'lbl-ink' }, svg); t.textContent = yr;
  }
  const place = (items, side) => {
    items.sort((p, q) => p.y - q.y);
    for (let i = 1; i < items.length; i++) if (items[i].y - items[i - 1].y < 13) items[i].y = items[i - 1].y + 13;
    for (const it of items) {
      const t = el('text', { x: side === 'l' ? x0 - 8 : x1 + 8, y: it.y + 4, 'text-anchor': side === 'l' ? 'end' : 'start', class: it.focus ? 'lbl-strong' : 'lbl-ink' }, svg);
      t.textContent = it.text;
    }
  };
  const L = [], R = [];
  for (const r of rows) {
    const c = r.s.color, f = r.s.key === focus;
    el('line', { x1: x0, x2: x1, y1: y(r.a), y2: y(r.b), stroke: c, 'stroke-width': f ? 2.5 : 2, 'stroke-linecap': 'round', 'stroke-dasharray': r.s.national ? '5 4' : null }, svg);
    el('circle', { cx: x0, cy: y(r.a), r: 4.5, fill: c, stroke: 'var(--surface)', 'stroke-width': 2 }, svg);
    el('circle', { cx: x1, cy: y(r.b), r: 4.5, fill: c, stroke: 'var(--surface)', 'stroke-width': 2 }, svg);
    const d = r.b - r.a;
    L.push({ y: y(r.a), text: `${truncate(r.s.label, narrow ? 9 : 16)} ${fmt(r.a, unit)}`, focus: f });
    R.push({ y: y(r.b), text: `${fmt(r.b, unit)} (${sgn(d, 0)})`, focus: f });
  }
  place(L, 'l'); place(R, 'r');
}

// ------------------------------------------------------------------ gap chart
export function gapChart(host, { points, mode, unit, latest, a, b, colorA, colorB, band = false }) {
  const GAPC = 'var(--ink-2)';   // the gap is a difference, not a place or group, so it takes no series color
  host.innerHTML = '';
  const W = Math.max(260, host.clientWidth), H = Math.max(130, host.clientHeight || 200);
  const pts = points.filter((p) => p.gap !== null);
  if (!pts.length) { host.textContent = 'No reportable gap.'; return; }
  const years = points.map((p) => p.year);
  const direct = mode === 'dumbbell' && W > 380;   // name each group beside its last dot
  const M = { t: 12, r: direct ? 118 : 16, b: 24, l: 38 };
  const bw0 = Math.min(26, (W - M.l - M.r) / years.length * 0.55);
  const inset = mode === 'line' ? 6 : bw0 / 2 + 8;   // the first bar or dot sits clear of the axis numbers
  const x = (yr) => M.l + inset + (years.length === 1 ? 0.5 : (years.indexOf(yr)) / (years.length - 1)) * (W - M.l - M.r - 2 * inset);
  const svg = el('svg', { viewBox: `0 0 ${W} ${H}`, role: 'img', 'aria-label': `Gap between ${a.label} and ${b.label}` }, host);
  const showBand = band && mode !== 'dumbbell' && pts.some((p) => p.gap_se);
  const m = (p) => 1.96 * (p.gap_se || 0);
  let vals = mode === 'dumbbell' ? pts.flatMap((p) => [p.a, p.b]) : showBand ? pts.flatMap((p) => [p.gap - m(p), p.gap + m(p)]) : pts.map((p) => p.gap);
  let lo = Math.min(...vals), hi = Math.max(...vals);
  if (mode !== 'dumbbell') { lo = Math.min(0, lo); }
  const pad = (hi - lo) * 0.12 || 2; hi += pad; if (mode === 'dumbbell') lo -= pad;
  const step = (hi - lo) > 30 ? 10 : 5;
  lo = Math.floor(lo / step) * step; hi = Math.ceil(hi / step) * step;
  const y = (v) => M.t + (1 - (v - lo) / (hi - lo)) * (H - M.t - M.b);
  for (let v = lo; v <= hi + 1e-9; v += step) {
    el('line', { x1: M.l, x2: W - M.r, y1: y(v), y2: y(v), stroke: 'var(--grid)' }, svg);
    const t = el('text', { x: M.l - 6, y: y(v) + 4, 'text-anchor': 'end' }, svg); t.textContent = v;
  }
  years.forEach((yr, i) => {
    if (years.length > 7 && i % 2 && i !== years.length - 1) return;
    const t = el('text', { x: x(yr), y: H - M.b + 16, 'text-anchor': 'middle' }, svg); t.textContent = yr;
  });
  const bw = bw0;
  if (showBand && mode === 'line') {   // advanced: each year's margin of error around the gap
    const up = pts.map((p) => `${x(p.year)},${y(p.gap + m(p))}`), dn = pts.map((p) => `${x(p.year)},${y(p.gap - m(p))}`).reverse();
    el('path', { d: `M${up.join('L')}L${dn.join('L')}Z`, fill: GAPC, opacity: 0.14 }, svg);
  }
  if (mode === 'bars') {
    // the bar itself says whether that year's gap differs from the latest: solid if it does, outlined if not
    for (const p of pts) {
      const top = y(Math.max(0, p.gap)), bot = y(Math.min(0, p.gap)), ns = p.latest_vs === 'ns';
      el('rect', { x: x(p.year) - bw / 2, y: top, width: bw, height: Math.max(1, bot - top), rx: 3,
        fill: p.year === latest ? 'var(--seq-700)' : ns ? 'var(--surface)' : 'var(--seq-400)',
        stroke: p.year === latest ? 'none' : ns ? 'var(--seq-400)' : 'none', 'stroke-width': 1.5, 'stroke-dasharray': ns ? '3 2' : '' }, svg);
      if (showBand && p.gap_se) el('line', { x1: x(p.year), x2: x(p.year), y1: y(p.gap + m(p)), y2: y(p.gap - m(p)), stroke: 'var(--ink-2)', 'stroke-width': 1.5 }, svg);
    }
  } else if (mode === 'dumbbell') {
    for (const p of pts) {
      el('line', { x1: x(p.year), x2: x(p.year), y1: y(p.a), y2: y(p.b), stroke: 'var(--axis)', 'stroke-width': 3, 'stroke-linecap': 'round' }, svg);
      el('circle', { cx: x(p.year), cy: y(p.a), r: 4.5, fill: colorA, stroke: 'var(--surface)', 'stroke-width': 2 }, svg);
      el('circle', { cx: x(p.year), cy: y(p.b), r: 4.5, fill: colorB, stroke: 'var(--surface)', 'stroke-width': 2 }, svg);
    }
    if (direct) {
      const l = pts.at(-1);
      let ya = y(l.a), yb = y(l.b);
      if (Math.abs(ya - yb) < 14) { const m = (ya + yb) / 2; ya = m + (ya < yb ? -7 : 7); yb = m + (yb <= ya ? -7 : 7); }
      for (const [v, yy, lab] of [[l.a, ya, a.label], [l.b, yb, b.label]]) {
        const t = el('text', { x: x(l.year) + 10, y: yy + 4, class: 'lbl-ink halo' }, svg);
        // whole numbers can disagree with the headline gap (287 − 250 = 37 against a gap of 36.1), so keep the decimal
        const r = Math.round(l.a) - Math.round(l.b) !== Math.round(l.gap);
        t.textContent = `${fmt(v, unit, r && unit !== '%')} ${truncate(lab, 13)}`;
      }
    }
  } else {
    el('path', { d: pts.map((p, i) => `${i ? 'L' : 'M'}${x(p.year)},${y(p.gap)}`).join(''), fill: 'none', stroke: GAPC, 'stroke-width': 2 }, svg);
  }
  if (mode === 'line') {
    for (const p of pts) {
      const ns = p.latest_vs === 'ns', isL = p.year === latest;
      el('circle', { cx: x(p.year), cy: y(p.gap), r: isL ? 4.5 : 4, fill: ns && !isL ? 'var(--surface)' : GAPC, stroke: ns && !isL ? GAPC : 'var(--surface)', 'stroke-width': 2 }, svg);
      if (isL) el('circle', { cx: x(p.year), cy: y(p.gap), r: 8, fill: 'none', stroke: GAPC, 'stroke-width': 1.5 }, svg);
    }
  }
  const hit = el('rect', { x: M.l, y: M.t, width: W - M.l - M.r, height: H - M.t - M.b, fill: 'transparent' }, svg);
  hit.addEventListener('pointermove', (e) => {
    const bb = svg.getBoundingClientRect();
    const px = (e.clientX - bb.left) * (W / bb.width);
    const yr = years.reduce((m, v) => (Math.abs(x(v) - px) < Math.abs(x(m) - px) ? v : m));
    const p = points.find((q) => q.year === yr);
    const sig = p.latest_vs ? { ns: `not measurably different from the ${latest} gap`, wider: `the ${latest} gap is measurably wider`, narrower: `the ${latest} gap is measurably narrower` }[p.latest_vs] : '';
    showTip(`<b>${yr}</b><div class="tt-row"><span>${a.label}</span><span>${fmt(p.a, unit, true)}</span></div><div class="tt-row"><span>${b.label}</span><span>${fmt(p.b, unit, true)}</span></div>` +
      `<div class="tt-row"><span>Gap</span><span>${p.gap === null ? '—' : p.gap.toFixed(1)}${band && p.gap_se ? ` ± ${(1.96 * p.gap_se).toFixed(1)}` : ''}</span></div>${sig ? `<div style="opacity:.8">${sig}</div>` : ''}`, e.clientX, e.clientY);
  });
  hit.addEventListener('pointerleave', hideTip);
}

// ------------------------------------------------------------------ percentile spread (latest year)
export function spreadChart(host, { places, year, colorOf, focus }) {
  host.innerHTML = '';
  const W = Math.max(260, host.clientWidth);
  const rows = places.map((p) => ({ p, v: p.points.find((q) => q.year === year) })).filter((r) => r.v && r.v.p10 != null && r.v.p90 != null);
  if (!rows.length) { host.textContent = 'Percentiles are not available for this selection.'; return; }
  const longest = Math.max(...rows.map((r) => Math.min(19, r.p.label.length)));   // room for the longest name, up to 19 letters
  const rowH = 34, M = { t: 18, r: 18, b: 24, l: Math.max(80, Math.min(150, longest * 6.8 + 14)) };
  const H = M.t + rows.length * rowH + M.b;
  // a fixed-height chart: the box doesn't stretch to fill a tall tile, so no empty band opens under the axis
  Object.assign(host.style, { minHeight: `${H}px`, flex: 'none' });
  const all = rows.flatMap((r) => [r.v.p10, r.v.p90]);
  let lo = Math.floor((Math.min(...all) - 5) / 10) * 10, hi = Math.ceil((Math.max(...all) + 5) / 10) * 10;
  const x = (v) => M.l + (v - lo) / (hi - lo) * (W - M.l - M.r);
  const svg = el('svg', { viewBox: `0 0 ${W} ${H}`, role: 'img', 'aria-label': 'Percentile spread' }, host);
  svg.style.height = `${H}px`;
  for (let v = lo; v <= hi; v += (hi - lo) > 80 ? 20 : 10) {
    el('line', { x1: x(v), x2: x(v), y1: M.t - 4, y2: H - M.b, stroke: 'var(--grid)' }, svg);
    const t = el('text', { x: x(v), y: H - M.b + 15, 'text-anchor': 'middle' }, svg); t.textContent = v;
  }
  const narrowH = W - M.l < 300;   // on a phone the full header doesn't fit beside the names
  const lab = el('text', { x: narrowH ? W - M.r : M.l, y: 10, 'text-anchor': narrowH ? 'end' : 'start' }, svg);
  lab.textContent = narrowH ? 'percentiles 10 · 25 · 50 · 75 · 90' : '10th · 25th · median · 75th · 90th percentile';
  rows.forEach((r, i) => {
    const cy = M.t + i * rowH + rowH / 2, c = colorOf(r.p.key), v = r.v;
    const t = el('text', { x: M.l - 10, y: cy + 4, 'text-anchor': 'end', class: r.p.key === focus ? 'lbl-strong' : 'lbl-ink' }, svg); t.textContent = truncate(r.p.label, 19);
    el('line', { x1: x(v.p10), x2: x(v.p90), y1: cy, y2: cy, stroke: c, 'stroke-width': 2, 'stroke-linecap': 'round' }, svg);
    el('rect', { x: x(v.p25), y: cy - 8, width: Math.max(2, x(v.p75) - x(v.p25)), height: 16, rx: 4, fill: c, opacity: 0.85 }, svg);
    el('line', { x1: x(v.p50), x2: x(v.p50), y1: cy - 9, y2: cy + 9, stroke: 'var(--surface)', 'stroke-width': 2.5 }, svg);
    for (const k of ['p10', 'p90']) el('circle', { cx: x(v[k]), cy, r: 3.5, fill: c, stroke: 'var(--surface)', 'stroke-width': 1.5 }, svg);
    const hit = el('rect', { x: M.l, y: cy - rowH / 2, width: W - M.l - M.r, height: rowH, fill: 'transparent' }, svg);
    hit.addEventListener('pointermove', (e) => showTip(`<b>${r.p.label}, ${year}</b>` +
      [['90th', 'p90'], ['75th', 'p75'], ['Median', 'p50'], ['25th', 'p25'], ['10th', 'p10']].map(([n, k]) => `<div class="tt-row"><span>${n}</span><span>${v[k].toFixed(0)}</span></div>`).join(''), e.clientX, e.clientY));
    hit.addEventListener('pointerleave', hideTip);
  });
}
