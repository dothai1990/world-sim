/* Tiện ích chung: dựng DOM, gọi API, định dạng số theo kiểu Việt Nam. */
'use strict';

function h(tag, attrs, ...kids) {
  const el = document.createElement(tag);
  if (attrs) {
    for (const [k, v] of Object.entries(attrs)) {
      if (v === null || v === undefined || v === false) continue;
      if (k === 'class') el.className = v;
      else if (k === 'text') el.textContent = v;
      else if (k.startsWith('on') && typeof v === 'function') el.addEventListener(k.slice(2), v);
      else if (k === 'style' && typeof v === 'object') Object.assign(el.style, v);
      else if (v === true) el.setAttribute(k, '');
      else el.setAttribute(k, v);
    }
  }
  for (const kid of kids.flat(Infinity)) {
    if (kid === null || kid === undefined || kid === false) continue;
    el.appendChild(typeof kid === 'string' || typeof kid === 'number' ? document.createTextNode(String(kid)) : kid);
  }
  return el;
}

function svg(tag, attrs, ...kids) {
  const el = document.createElementNS('http://www.w3.org/2000/svg', tag);
  if (attrs) for (const [k, v] of Object.entries(attrs)) {
    if (v === null || v === undefined || v === false) continue;
    if (k === 'text') el.textContent = v;
    else el.setAttribute(k, v);
  }
  for (const kid of kids.flat(Infinity)) if (kid) el.appendChild(typeof kid === 'string' ? document.createTextNode(kid) : kid);
  return el;
}

function clear(el) { while (el.firstChild) el.removeChild(el.firstChild); return el; }

async function api(path, body) {
  const opt = body === undefined ? {} : { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) };
  let r;
  try { r = await fetch(path, opt); } catch (e) { throw new Error('Không kết nối được với máy chủ.'); }
  let d = null;
  try { d = await r.json(); } catch (e) { /* bỏ qua */ }
  if (!r.ok || (d && d.error)) throw new Error((d && d.error) || 'Máy gặp lỗi, hãy thử lại.');
  return d;
}

function debounce(fn, ms) {
  let t;
  return (...a) => { clearTimeout(t); t = setTimeout(() => fn(...a), ms); };
}

/* ---------- số theo kiểu Việt Nam: dấu phẩy thập phân, dấu chấm hàng nghìn ---------- */
const NF = {};
function nf(min, max) {
  const k = min + ':' + max;
  return NF[k] || (NF[k] = new Intl.NumberFormat('vi-VN', { minimumFractionDigits: min, maximumFractionDigits: max }));
}
function sig(v, n = 3) {
  if (v === null || v === undefined || Number.isNaN(v)) return '—';
  if (v === 0) return '0';
  const a = Math.abs(v);
  const dec = Math.min(6, Math.max(0, n - 1 - Math.floor(Math.log10(a))));
  return nf(0, dec).format(v);
}
function pct(v, d = 1) { return v === null || v === undefined ? '—' : nf(d, d).format(v * 100) + '%'; }
function fcount(v) {
  if (v === null || v === undefined) return '—';
  const a = Math.abs(v);
  if (a >= 1e9) return sig(v / 1e9, 3) + ' tỷ';
  if (a >= 1e6) return sig(v / 1e6, 3) + ' triệu';
  if (a >= 1000) return nf(0, 0).format(Math.round(v));
  return sig(v, 3);
}
function fval(v, ind) {
  if (v === null || v === undefined) return '—';
  if (ind.kind === 'count') return fcount(v);
  if (ind.kind === 'fraction' && ind.internal) return sig(v, 3);
  return pct(v, 1);
}
function sgn(v) { return v > 0 ? '+' : v < 0 ? '−' : ''; }
function fdelta(v, ind) {
  if (v === null || v === undefined) return '—';
  const a = Math.abs(v);
  if (ind.kind === 'count') return sgn(v) + fcount(a);
  if (ind.kind === 'fraction' && ind.internal) return sgn(v) + sig(a, 2);
  const d = a >= 0.01 ? 1 : 2;
  return sgn(v) + nf(d, d).format(a * 100) + ' điểm %';
}
function unitText(ind) {
  if (ind.kind === 'count') return ind.unit || '';
  return '';
}
function axisNum(v, kind) {
  const a = Math.abs(v);
  if (kind === 'count') {
    if (a >= 1e9) return sig(v / 1e9, 2) + ' tỷ';
    if (a >= 1e6) return sig(v / 1e6, 2) + ' tr';
    if (a >= 1e4) return sig(v / 1e3, 3) + ' nghìn';
    return a < 10 ? sig(v, 2) : nf(0, 0).format(v);
  }
  return nf(0, a < 0.1 ? 1 : 0).format(v * 100) + '%';
}
function monthLabel(step, startYear) {
  return 'tháng ' + (step % 12 + 1) + ' năm ' + (startYear + Math.floor(step / 12));
}
function monthShort(step, startYear) {
  return (step % 12 + 1) + '/' + (startYear + Math.floor(step / 12));
}
function fmtDate(s) {
  const m = /^(\d{4})-(\d\d)-(\d\d) (\d\d:\d\d)$/.exec(s || '');
  return m ? `${m[3]}/${m[2]}/${m[1]} ${m[4]}` : (s || '—');
}
function niceTicks(lo, hi, n = 4) {
  if (!(hi > lo)) { const d = Math.abs(lo) * 0.05 || 1; lo -= d; hi += d; }
  const raw = (hi - lo) / n;
  const p = Math.pow(10, Math.floor(Math.log10(raw)));
  const f = raw / p;
  const step = (f < 1.5 ? 1 : f < 3 ? 2 : f < 7 ? 5 : 10) * p;
  const a = Math.floor(lo / step) * step, b = Math.ceil(hi / step) * step;
  const out = [];
  for (let v = a; v <= b + step / 2; v += step) out.push(Math.abs(v) < step / 1e6 ? 0 : v);
  return out;
}

/* ---------- ô gợi ý (autocomplete) ---------- */
function attachSuggest(input, fetchItems, onPick) {
  const box = h('div', { class: 'suggest', role: 'listbox', hidden: true });
  input.parentNode.style.position = 'relative';
  input.parentNode.appendChild(box);
  let items = [], idx = -1, seq = 0;
  const close = () => { box.hidden = true; idx = -1; };
  const draw = () => {
    clear(box);
    items.forEach((it, i) => {
      box.appendChild(h('div', { class: 'sg-item' + (i === idx ? ' on' : '') + (it.dim ? ' dim' : ''), role: 'option',
        onmousedown: (e) => { e.preventDefault(); pick(it); } },
        h('span', { class: 'sg-name' }, it.name), h('span', { class: 'sg-kind' }, it.note || '')));
    });
    box.hidden = !items.length;
  };
  const pick = (it) => { close(); onPick(it); };
  const run = debounce(async () => {
    const my = ++seq;
    let r = [];
    try { r = await fetchItems(input.value); } catch (e) { r = []; }
    if (my !== seq) return;
    items = r; idx = -1; draw();
  }, 120);
  input.addEventListener('input', run);
  input.addEventListener('focus', run);
  input.addEventListener('blur', () => setTimeout(close, 150));
  input.addEventListener('keydown', (e) => {
    if (box.hidden) return;
    if (e.key === 'ArrowDown') { idx = Math.min(items.length - 1, idx + 1); draw(); e.preventDefault(); }
    else if (e.key === 'ArrowUp') { idx = Math.max(0, idx - 1); draw(); e.preventDefault(); }
    else if (e.key === 'Enter') { if (idx >= 0) { pick(items[idx]); e.preventDefault(); } else if (items.length) { pick(items[0]); e.preventDefault(); } }
    else if (e.key === 'Escape') close();
  });
  return { close };
}

/* ---------- màu ---------- */
const COL = {
  ink: '#191919', ink2: '#666666', grid: '#e7e7e7', axis: '#c2c2c2', surface: '#ffffff',
  blue: '#257de0', blueDeep: '#1b64be', baseGrey: '#8a8a8a', red: '#d03a3b', mid: '#efefef',
  seq: ['#cce3fd', '#9dc8f7', '#6aabf1', '#338ced', '#2370cd', '#1757ac', '#0e3d7e'],
  cat: ['#257de0', '#f47230', '#00b894', '#f2a600', '#ee7fac', '#008a17', '#6a4ce2', '#ec4647'],
};
function hex2rgb(x) { return [1, 3, 5].map((i) => parseInt(x.slice(i, i + 2), 16)); }
function rgb2hex(c) { return '#' + c.map((v) => Math.round(v).toString(16).padStart(2, '0')).join(''); }
function mix(a, b, t) { const A = hex2rgb(a), B = hex2rgb(b); return rgb2hex(A.map((v, i) => v + (B[i] - v) * t)); }
const DIV_BINS = 5;
/* thang phân kỳ: xanh (tăng) và đỏ (giảm), giữa là xám; mỗi nhánh 5 bậc */
function divColor(v, max) {
  if (v === null || v === undefined || !(max > 0)) return null;
  const t = Math.min(1, Math.abs(v) / max);
  const bin = Math.ceil(t * DIV_BINS - 1e-9);
  if (bin <= 0) return COL.mid;
  const pole = v > 0 ? COL.blueDeep : COL.red;
  return mix(COL.mid, pole, 0.18 + 0.82 * (bin - 1) / (DIV_BINS - 1));
}
function divLegendColors() {
  const out = [];
  for (let b = DIV_BINS; b >= 1; b--) out.push(divColor(-b / DIV_BINS, 1));
  out.push(COL.mid);
  for (let b = 1; b <= DIV_BINS; b++) out.push(divColor(b / DIV_BINS, 1));
  return out;
}
function seqColor(t) {
  if (t === null || t === undefined || Number.isNaN(t)) return null;
  const i = Math.min(COL.seq.length - 1, Math.max(0, Math.floor(t * COL.seq.length)));
  return COL.seq[i];
}
