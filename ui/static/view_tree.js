/* Màn 6: cây nhánh theo điểm bắt đầu. Mở kết quả hoặc chọn hai lần chạy để so sánh. */
'use strict';

function stopReasonText(r) {
  if (r.stop_reason === 'until') return 'Chạy hết';
  if (r.stop_reason === 'branch') return `Dừng ở ${r.stop_label}, điểm rẽ nhánh`;
  if (r.stop_reason === 'spread') return `Dừng ở ${r.stop_label}, kết quả phân tán quá rộng`;
  return `Dừng ở ${r.stop_label}`;
}

async function viewTree(main) {
  const page = h('div', { class: 'page' });
  main.appendChild(page);
  page.appendChild(h('div', { class: 'loading' }, h('span', { class: 'spinner' }), ' Đang tải'));
  const { runs } = await api('/api/runs');
  clear(page);
  const byId = {};
  runs.forEach((r) => { byId[r.id] = r; });
  const rawParent = (r) => {
    if (r.is_base) return null;
    for (const k of [r.from_run, r.base_run, r.compares[0]]) if (k && k !== r.id && byId[k]) return byId[k];
    return null;
  };
  // không để vòng lặp: đi ngược lên cha, gặp lại chính mình thì bỏ cha đó
  const parentOf = (r) => {
    const p = rawParent(r);
    if (!p) return null;
    const seen = new Set([r.id]);
    for (let q = p; q; q = rawParent(q)) { if (seen.has(q.id)) return null; seen.add(q.id); }
    return p;
  };
  const kids = {};
  const roots = {};
  runs.forEach((r) => {
    const p = parentOf(r);
    if (p) (kids[p.id] = kids[p.id] || []).push(r);
    else (roots[r.snapshot] = roots[r.snapshot] || []).push(r);
  });
  const sel = new Set();
  const cmpBar = h('div', { class: 'cmpbar', hidden: true });
  const rowEls = {};

  function baseFor(r) {
    const p = parentOf(r);
    if (p && p.is_base) return p;
    if (p) { let q = p; while (q && !q.is_base) q = parentOf(q); if (q) return q; }
    return null;
  }
  function openUrl(r) {
    if (r.compares.length) return `#/ket-qua/${r.compares[0]}/${r.id}`;
    const b = baseFor(r);
    return b ? `#/ket-qua/${b.id}/${r.id}` : null;
  }
  function order2(a, b) {
    const ka = a.is_base ? 0 : 1, kb = b.is_base ? 0 : 1;
    if (ka !== kb) return ka < kb ? [a, b] : [b, a];
    if (a.intervened.length !== b.intervened.length) return a.intervened.length < b.intervened.length ? [a, b] : [b, a];
    return a.ts <= b.ts ? [a, b] : [b, a];
  }
  let swapped = false;
  function drawBar() {
    clear(cmpBar);
    cmpBar.hidden = sel.size === 0;
    if (!sel.size) return;
    if (sel.size !== 2) {
      cmpBar.append(h('span', {}, `Đã chọn ${sel.size}`), h('span', { class: 'muted' }, 'Chọn hai lần chạy để so sánh'));
      return;
    }
    let [a, b] = order2(...[...sel].map((i) => byId[i]));
    if (swapped) [a, b] = [b, a];
    cmpBar.append(h('span', {}, `Gốc: ${a.desc} · Nhánh: ${b.desc}`),
      h('button', { class: 'btn ghost', onclick: () => { swapped = !swapped; drawBar(); } }, 'Đổi chỗ'),
      h('button', { class: 'btn primary', onclick: () => { location.hash = `#/ket-qua/${a.id}/${b.id}`; } }, 'So sánh'));
  }

  function rowEl(r, depth) {
    const url = openUrl(r);
    const cb = h('input', { type: 'checkbox', 'aria-label': 'Chọn', onchange: () => {
      if (cb.checked) sel.add(r.id); else sel.delete(r.id);
      el.classList.toggle('sel', cb.checked); swapped = false; drawBar();
    } });
    const el = h('div', { class: 'runrow' + (depth ? ' indent' : ''), style: depth > 1 ? { marginLeft: 28 * depth + 'px' } : null },
      cb,
      h('div', {},
        h('div', { class: 'title', title: r.id }, h('span', { class: 'tag' }, r.is_base ? 'Gốc' : 'Nhánh'), h('strong', {}, r.desc),
          r.fp_ok ? null : h('span', { class: 'tag' }, 'Mô hình cũ')),
        h('div', { class: 'meta' }, h('span', {}, fmtDate(r.date)), h('span', {}, `${r.runs} lần chạy`), h('span', {}, stopReasonText(r)))),
      url ? h('a', { class: 'btn', href: url }, 'Mở') : h('span', { class: 'muted' }, '—'));
    rowEls[r.id] = el;
    return el;
  }
  function walk(r, depth, out) {
    out.push(rowEl(r, depth));
    (kids[r.id] || []).sort((a, b) => a.ts - b.ts).forEach((k) => walk(k, depth + 1, out));
  }

  page.appendChild(h('h1', { style: { fontSize: '20px' } }, 'Các nhánh'));
  const snaps = Object.keys(roots).sort().reverse();
  if (!snaps.length) page.appendChild(h('div', { class: 'muted' }, '—'));
  snaps.forEach((sid) => {
    const [reg, yr] = sid.split('@');
    const items = [];
    roots[sid].sort((a, b) => (b.is_base - a.is_base) || (b.ts - a.ts)).forEach((r) => walk(r, 0, items));
    page.appendChild(h('div', { class: 'group' }, h('h2', {}, `${regionName(reg)} · bắt đầu ${yr}`), items));
  });
  main.appendChild(cmpBar);
}
