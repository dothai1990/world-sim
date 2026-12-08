/* Biểu đồ vẽ tay bằng SVG: dải theo thời gian (mốc so xám, nhánh có màu, số thật nét đứt) và cột chênh lệch. */
'use strict';

const TL = { ml: 58, mr: 14, mt: 12, mb: 26 };

/* spec: {steps, base:{p10,p50,p90}, branch:{...}, startYear, ind:{kind,internal}, marks:[{step,label}], maxStep, height,
   baseName, branchName (tên hiện ở chú thích), real: [{step, value}] số thật vẽ nét đứt (tuỳ chọn), mark: chữ dấu "mô hình chưa pass" vẽ ở góc (tuỳ chọn)} */
function timelineChart(host, spec) {
  clear(host);
  const W = Math.max(280, host.clientWidth || 520), H = spec.height || 200;
  const steps = spec.steps, n = steps.length;
  const maxStep = spec.maxStep === undefined ? steps[n - 1] : spec.maxStep;
  const last = steps.findIndex((s) => s > maxStep);
  const m = last < 0 ? n : last;
  const all = [];
  for (const k of ['base', 'branch']) for (const p of ['p10', 'p90']) for (let i = 0; i < m; i++) if (spec[k][p][i] !== null) all.push(spec[k][p][i]);
  const real = (spec.real || []).filter((r) => r.step <= maxStep && r.value !== null);
  real.forEach((r) => all.push(r.value));
  let lo = Math.min(...all), hi = Math.max(...all);
  if (spec.ind.kind !== 'count') lo = Math.min(lo, 0);
  const ticks = niceTicks(lo, hi, 4);
  const y0 = ticks[0], y1 = ticks[ticks.length - 1];
  const x = (s) => TL.ml + (s / maxStep) * (W - TL.ml - TL.mr);
  const y = (v) => H - TL.mb - ((v - y0) / (y1 - y0 || 1)) * (H - TL.mb - TL.mt);
  const root = svg('svg', { width: W, height: H, viewBox: `0 0 ${W} ${H}`, role: 'img', tabindex: 0,
    'aria-label': spec.label + ': dải 10–90% của ' + (spec.baseName || 'mốc so') + ' và ' + (spec.branchName || 'nhánh') });
  // lưới ngang
  ticks.forEach((t) => {
    root.appendChild(svg('line', { x1: TL.ml, x2: W - TL.mr, y1: y(t), y2: y(t), stroke: t === y0 ? COL.axis : COL.grid, 'stroke-width': 1 }));
    root.appendChild(svg('text', { x: TL.ml - 8, y: y(t) + 4, 'text-anchor': 'end', fill: COL.ink2, 'font-size': 11 }, axisNum(t, spec.ind.kind)));
  });
  // trục thời gian: mốc đầu mỗi năm
  for (let s = 0; s <= maxStep; s += 12) {
    const yr = spec.startYear + s / 12;
    if (maxStep > 12 * 8 && (s / 12) % 2 === 1 && s !== maxStep) continue;
    root.appendChild(svg('text', { x: x(s), y: H - 8, 'text-anchor': s === 0 ? 'start' : 'middle', fill: COL.ink2, 'font-size': 11 }, String(yr)));
  }
  const band = (d, color, op) => {
    let p = '';
    for (let i = 0; i < m; i++) p += (i ? 'L' : 'M') + x(steps[i]).toFixed(1) + ' ' + y(d.p90[i]).toFixed(1);
    for (let i = m - 1; i >= 0; i--) p += 'L' + x(steps[i]).toFixed(1) + ' ' + y(d.p10[i]).toFixed(1);
    return svg('path', { d: p + 'Z', fill: color, 'fill-opacity': op });
  };
  const line = (d, color) => {
    let p = '';
    for (let i = 0; i < m; i++) p += (i ? 'L' : 'M') + x(steps[i]).toFixed(1) + ' ' + y(d.p50[i]).toFixed(1);
    return svg('path', { d: p, fill: 'none', stroke: color, 'stroke-width': 2, 'stroke-linejoin': 'round', 'stroke-linecap': 'round' });
  };
  root.appendChild(band(spec.base, COL.baseGrey, 0.2));
  root.appendChild(band(spec.branch, COL.blue, 0.16));
  root.appendChild(line(spec.base, COL.baseGrey));
  root.appendChild(line(spec.branch, COL.blue));
  // số thật: nét đứt, chấm ở từng năm đo được
  if (real.length) {
    let p = '';
    real.forEach((r, i) => { p += (i ? 'L' : 'M') + x(r.step).toFixed(1) + ' ' + y(r.value).toFixed(1); });
    root.appendChild(svg('path', { d: p, fill: 'none', stroke: COL.ink, 'stroke-width': 1.6, 'stroke-dasharray': '5 4', opacity: 0.8 }));
    real.forEach((r) => root.appendChild(svg('circle', { cx: x(r.step), cy: y(r.value), r: 2.6, fill: COL.surface, stroke: COL.ink, 'stroke-width': 1.4 })));
  }
  if (spec.mark) root.appendChild(svg('text', { x: W - TL.mr - 2, y: TL.mt + 10, 'text-anchor': 'end', fill: '#9a6a00', 'font-size': 11, 'font-weight': 600 }, spec.mark));
  // vạch lúc nhập
  (spec.marks || []).forEach((mk) => {
    if (mk.step > maxStep) return;
    const g = svg('g', {});
    g.appendChild(svg('title', {}, mk.label));
    g.appendChild(svg('line', { x1: x(mk.step), x2: x(mk.step), y1: TL.mt, y2: H - TL.mb, stroke: COL.ink2, 'stroke-width': 1, opacity: 0.7 }));
    g.appendChild(svg('path', { d: `M${x(mk.step) - 4} ${TL.mt - 2}h8l-4 6z`, fill: COL.ink2 }));
    root.appendChild(g);
  });
  // điểm cuối
  const e = m - 1;
  root.appendChild(svg('circle', { cx: x(steps[e]), cy: y(spec.base.p50[e]), r: 4, fill: COL.baseGrey, stroke: COL.surface, 'stroke-width': 2 }));
  root.appendChild(svg('circle', { cx: x(steps[e]), cy: y(spec.branch.p50[e]), r: 4, fill: COL.blue, stroke: COL.surface, 'stroke-width': 2 }));
  // con trỏ và chú thích
  const cross = svg('line', { y1: TL.mt, y2: H - TL.mb, stroke: COL.ink2, 'stroke-width': 1, visibility: 'hidden' });
  root.appendChild(cross);
  const tip = h('div', { class: 'chart-tip', hidden: true });
  host.style.position = 'relative';
  host.appendChild(root);
  host.appendChild(tip);
  let cur = -1;
  const show = (i) => {
    i = Math.max(0, Math.min(m - 1, i));
    cur = i;
    cross.setAttribute('x1', x(steps[i]));
    cross.setAttribute('x2', x(steps[i]));
    cross.setAttribute('visibility', 'visible');
    const b = spec.base, r = spec.branch, ind = spec.ind;
    clear(tip);
    tip.appendChild(h('div', { class: 'tt-h' }, monthLabel(steps[i], spec.startYear)));
    const row = (name, d, color) => h('div', { class: 'tt-r' },
      h('span', { class: 'tt-key', style: { background: color } }),
      h('strong', {}, fval(d.p50[i], ind)),
      h('span', { class: 'tt-s' }, name + ' · ' + fval(d.p10[i], ind) + ' đến ' + fval(d.p90[i], ind)));
    tip.appendChild(row(spec.branchName || 'Nhánh', r, COL.blue));
    tip.appendChild(row(spec.baseName || 'Mốc so', b, COL.baseGrey));
    const rl = real.find((q) => q.step === steps[i]);
    if (rl) tip.appendChild(h('div', { class: 'tt-r' }, h('span', { class: 'tt-key', style: { background: COL.ink } }), h('strong', {}, fval(rl.value, ind)), h('span', { class: 'tt-s' }, 'Số thật')));
    tip.hidden = false;
    const px = x(steps[i]);
    const tw = tip.offsetWidth;
    tip.style.left = Math.max(4, Math.min(W - tw - 4, px + 12 > W - tw ? px - tw - 12 : px + 12)) + 'px';
    tip.style.top = TL.mt + 'px';
  };
  const hide = () => { cross.setAttribute('visibility', 'hidden'); tip.hidden = true; cur = -1; };
  const fromEvent = (ev) => {
    const rc = root.getBoundingClientRect();
    const s = ((ev.clientX - rc.left - TL.ml) / (W - TL.ml - TL.mr)) * maxStep;
    let best = 0, bd = 1e9;
    for (let i = 0; i < m; i++) { const d = Math.abs(steps[i] - s); if (d < bd) { bd = d; best = i; } }
    return best;
  };
  root.addEventListener('pointermove', (ev) => show(fromEvent(ev)));
  root.addEventListener('pointerleave', hide);
  root.addEventListener('focus', () => show(m - 1));
  root.addEventListener('blur', hide);
  root.addEventListener('keydown', (ev) => {
    if (ev.key === 'ArrowLeft') { show((cur < 0 ? m - 1 : cur) - 1); ev.preventDefault(); }
    if (ev.key === 'ArrowRight') { show((cur < 0 ? m - 1 : cur) + 1); ev.preventDefault(); }
  });
  return root;
}

/* rows: [{label, d, lo, hi, text, title}] — cột nằm ngang từ đường 0, râu là khoảng 10–90% */
function deltaBars(host, rows, opts = {}) {
  clear(host);
  const W = Math.max(320, host.clientWidth || 640), rowH = 34, ml = opts.labelW || 170, mr = 120;
  const H = rows.length * rowH + 22;
  const ext = Math.max(1e-12, ...rows.map((r) => Math.max(Math.abs(r.lo), Math.abs(r.hi), Math.abs(r.d))));
  const half = (W - ml - mr) / 2;
  const x0 = ml + half;
  const X = (v) => x0 + (v / ext) * half;
  const root = svg('svg', { width: W, height: H, viewBox: `0 0 ${W} ${H}`, role: 'img', 'aria-label': opts.aria || 'Chênh lệch theo nhóm' });
  root.appendChild(svg('line', { x1: x0, x2: x0, y1: 4, y2: H - 18, stroke: COL.axis, 'stroke-width': 1 }));
  rows.forEach((r, i) => {
    const cy = 8 + i * rowH + rowH / 2 - 4;
    const g = svg('g', { tabindex: 0 });
    g.appendChild(svg('title', {}, r.title || r.label));
    g.appendChild(svg('text', { x: ml - 12, y: cy + 4, 'text-anchor': 'end', fill: COL.ink, 'font-size': 13 }, r.label));
    const bh = 16, by = cy - bh / 2;
    const pos = r.d >= 0;
    const xe = X(r.d);
    const w = Math.abs(xe - x0);
    const color = pos ? COL.blue : COL.red;
    if (w < 1) {
      g.appendChild(svg('line', { x1: x0, x2: x0, y1: by, y2: by + bh, stroke: COL.ink2, 'stroke-width': 2 }));
    } else if (w < 9) {
      g.appendChild(svg('rect', { x: Math.min(x0, xe), y: by, width: w, height: bh, fill: color }));
    } else {
      const d = pos
        ? `M${x0} ${by}H${xe - 4}a4 4 0 0 1 4 4V${by + bh - 4}a4 4 0 0 1 -4 4H${x0}Z`
        : `M${x0} ${by}H${xe + 4}a4 4 0 0 0 -4 4V${by + bh - 4}a4 4 0 0 0 4 4H${x0}Z`;
      g.appendChild(svg('path', { d, fill: color }));
    }
    // râu
    g.appendChild(svg('line', { x1: X(r.lo), x2: X(r.hi), y1: cy, y2: cy, stroke: COL.ink, 'stroke-width': 1.5, opacity: 0.55 }));
    [r.lo, r.hi].forEach((v) => g.appendChild(svg('line', { x1: X(v), x2: X(v), y1: cy - 4, y2: cy + 4, stroke: COL.ink, 'stroke-width': 1.5, opacity: 0.55 })));
    const tx = Math.max(X(r.hi), X(r.d), x0) + 8;
    const left = X(r.lo) < x0 - 60 && X(r.hi) <= x0 + 4;
    g.appendChild(svg('text', { x: left ? Math.min(X(r.lo), X(r.d)) - 8 : tx, y: cy + 4, 'text-anchor': left ? 'end' : 'start', fill: COL.ink, 'font-size': 12, 'font-weight': 600 }, r.text));
    root.appendChild(g);
  });
  host.appendChild(root);
  return root;
}
